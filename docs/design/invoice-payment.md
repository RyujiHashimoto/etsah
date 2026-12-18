# invoice_payment 契約パターン設計

- 状態: 実装済み（v0.1.0、2026-12-19）
- 日付: 2026-12-19
- 対象: Etsah のパターン層、`data_policy`、`security.json`
- 関連: [domain-coverage.md](../domain-coverage.md)、[PATTERNS.md](../../patterns/PATTERNS.md)、[information-flow.md](../information-flow.md)

## 1. 目的

請求書の受領、承認、支払指示、支払結果の記録を一つの契約にする。財務の網羅マトリクスで「未」になっている「請求書払い」を、専用のパターン、`data_policy`、ラベル付き例、テストで埋める。

次のものは含めない。

- 銀行 API の実行、振込の取消、着金の消込
- 会計仕訳、税区分、源泉徴収、為替差損益
- 発注・検収・請求の三者照合（3-way match）
- 支払権限の職務分離（SoD）の実行時検査
- 二重支払いの実行時防止（冪等キーストア）
- 与信、不正検知、支払先の実在確認
- 銀行口座番号の検証、IBAN/SWIFT の妥当性

これらは実行時統制または専門家の確認事項として、`security.json` の `unresolved` またはドキュメントに残す。

## 2. ドメインモデル

| エンティティ | フィールド | 型 | ラベル | 用途 |
|---|---|---|---|---|
| `Vendor` | `id` | `Id` | - | 支払先の識別 |
| | `name` | `String` | `internal` | 支払先名 |
| | `contact_email` | `Email` | `pii` | 連絡先 |
| `Invoice` | `id` | `Id` | - | 請求書の識別 |
| | `vendor` | `Vendor` | `internal` | 支払先 |
| | `invoice_number` | `String` | `internal` | 請求書番号 |
| | `amount` | `Money` | `internal` | 請求金額 |
| | `currency` | `String` | `internal` | 通貨 |
| | `issue_date` | `Date` | `internal` | 発行日 |
| | `due_date` | `Date` | `internal` | 支払期限 |
| | `description` | `String` | `pii` | 摘要。個人情報を含み得る |
| | `status` | `String` | `internal` | 状態 |
| `Payment` | `id` | `Id` | - | 支払の識別 |
| | `invoice` | `Invoice` | `internal` | 対象請求書 |
| | `amount` | `Money` | `internal` | 支払額 |
| | `scheduled_date` | `Date` | `internal` | 支払予定日 |
| | `status` | `String` | `internal` | 状態 |
| | `idempotency_key` | `String` | `internal` | 二重支払い防止のキー。一意性は実行時統制 |

`description` を `pii` にするのは、摘要に個人名や取引内容が入り得るためである。銀行口座はこのパターンのエンティティに含めない。口座番号を契約に持ち込む場合は、アプリ側で `secret` を追加し、`net(*)` の拒否を強める。

## 3. スロット

| スロット | 型 | 必須 | 説明 |
|---|---|---|---|
| `entity` | `entity` | はい | 請求書エンティティ |
| `payment` | `entity` | はい | 支払エンティティ。省略すると支払の流れが監査できない |
| `requester` | `role` | はい | 請求書を起票するロール。例: `employee` |
| `approver` | `role` | はい | 承認者のロール。例: `finance_manager`。`*` は不可 |
| `payer` | `role` | はい | 支払を実行するロール。例: `payment_operator` |
| `network` | `string` | はい | 支払ネットワーク。例: `bank` |
| `max_amount` | `rate` | いいえ | 設定値。現状は宣言のみ。金額との比較はしない。法的上限ではない |
| `on_paid` | `hook` | いいえ | 支払後の処理。消込は別パターン |

`payer` を必須にすることで、承認者と支払実行者を別のロールとして宣言できる。ただし、同じ人物が両方を兼ねていないことの検査は実行時統制であり、契約層ではロールの分離だけを宣言する。

`max_amount` は `rate` 型の非負の十進数として扱う。`amount` とのクロスフィールド比較は、現在の `constraints` がスロット同士の比較しかできないため、このパターンでは行わない。アプリ側の `pre` 条件または実行時統制に委ねる。

## 4. 効果

```text
read(invoices)
read(payments)
write(invoices)
write(payments)
net(network)
spend(network)
notify(approver)
notify(requester)
emit(audit)
```

`read(invoices)` は請求書の取得、`write(invoices)` は承認・差し戻し・却下の状態更新、`write(payments)` は支払レコードの作成、`net(network)` は銀行などの支払ネットワークへの送信、`spend(network)` は支払金額の計上、`notify(approver)` は承認依頼、`notify(requester)` は差し戻し・却下・失敗の通知、`emit(audit)` は承認・支払・消込の監査である。

`spend` は契約層の予算効果であり、このパターン単体では予算残高を保存しない。`ai_task` と組み合わせる場合は、`approval_gate` の `action: spend` を必須にする。

## 5. 状態遷移

| From | イベント | To | 効果 |
|---|---|---|---|
| `draft` | `submit` | `submitted` | `notify(approver)` |
| `submitted` | `approve` | `approved` | `emit(audit)` |
| `submitted` | `return` | `returned` | `notify(requester)` |
| `submitted` | `reject` | `rejected` | `notify(requester)` |
| `returned` | `resubmit` | `submitted` | `notify(approver)` |
| `approved` | `schedule` | `scheduled` | `write(payments)` |
| `scheduled` | `pay` | `paid` | `net(network)` |
| `scheduled` | `fail` | `failed` | `notify(requester)` |
| `scheduled` | `cancel` | `cancelled` | `notify(requester)` |
| `failed` | `retry` | `scheduled` | `write(payments)` |
| `paid` | `reconcile` | `reconciled` | `emit(audit)` |

`paid` は「支払ネットワークへの送信が成功した」状態であり、着金の消込や会計仕訳の完了を意味しない。`reconciled` は消込の記録であり、銀行明細との一致をこのパターンが検査するものではない。

## 6. data_policy

```json
{
  "labels": ["pii", "internal"],
  "sources": {
    "entity": ["pii", "internal"],
    "payment": ["internal"]
  },
  "sinks": {
    "write(invoices)": {"accepts": ["pii", "internal"]},
    "write(payments)": {"accepts": ["internal"]},
    "net(network)": {"accepts": ["internal"]},
    "spend(network)": {"accepts": ["internal"]},
    "notify(approver)": {"accepts": ["pii", "internal"]},
    "notify(requester)": {"accepts": ["pii", "internal"]},
    "emit(audit)": {"accepts": ["internal"]}
  },
  "rejects": {
    "net(*)": ["pii"]
  }
}
```

この設計で期待する `security.json` の保証:

- `no pii to net(bank)`
- `no pii to spend(bank)`
- `no pii to write(payments)`
- `no pii to emit(audit)`
- `no pii to net(*)`

`write(invoices)`、`notify(approver)`、`notify(requester)` は `pii` を受け入れる。支払ネットワーク、支払レコード、監査ログは `internal` だけを受け付ける。

## 7. registry 案

```json
{
  "name": "invoice_payment",
  "version": "0.1.0",
  "intent": "請求書の承認、支払指示、支払結果の記録を契約にし、支払ネットワークと監査には internal だけを流す",
  "tags": ["invoice", "payment", "bank", "finance", "approval", "請求書", "支払", "銀行", "承認"],
  "slots": {
    "entity": {"type": "entity", "required": true, "desc": "請求書エンティティ"},
    "payment": {"type": "entity", "required": true, "desc": "支払エンティティ"},
    "requester": {"type": "role", "required": true, "desc": "請求書を起票するロール"},
    "approver": {"type": "role", "required": true, "desc": "承認者のロール。* は不可"},
    "payer": {"type": "role", "required": true, "desc": "支払を実行するロール"},
    "network": {"type": "string", "required": true, "desc": "支払ネットワーク。例: bank"},
    "max_amount": {"type": "rate", "required": false, "desc": "設定値。現状は宣言のみで、金額との比較はしない。法的上限ではない"},
    "on_paid": {"type": "hook", "required": false, "desc": "支払後の処理。消込は別パターン"}
  },
  "requires_fields": {"amount": "Money", "status": "String", "due_date": "Date"},
  "bound_roles": ["requester", "approver", "payer"],
  "effects": [
    "read(invoices)",
    "read(payments)",
    "write(invoices)",
    "write(payments)",
    "net(network)",
    "spend(network)",
    "notify(approver)",
    "notify(requester)",
    "emit(audit)"
  ],
  "data_policy": {
    "labels": ["pii", "internal"],
    "sources": {"entity": ["pii", "internal"], "payment": ["internal"]},
    "sinks": {
      "write(invoices)": {"accepts": ["pii", "internal"]},
      "write(payments)": {"accepts": ["internal"]},
      "net(network)": {"accepts": ["internal"]},
      "spend(network)": {"accepts": ["internal"]},
      "notify(approver)": {"accepts": ["pii", "internal"]},
      "notify(requester)": {"accepts": ["pii", "internal"]},
      "emit(audit)": {"accepts": ["internal"]}
    },
    "rejects": {"net(*)": ["pii"]}
  },
  "states": ["draft", "submitted", "approved", "returned", "rejected", "scheduled", "paid", "failed", "cancelled", "reconciled"],
  "transitions": [
    {"from": "draft", "on": "submit", "to": "submitted", "effect": "notify(approver)"},
    {"from": "submitted", "on": "approve", "to": "approved", "effect": "emit(audit)"},
    {"from": "submitted", "on": "return", "to": "returned", "effect": "notify(requester)"},
    {"from": "submitted", "on": "reject", "to": "rejected", "effect": "notify(requester)"},
    {"from": "returned", "on": "resubmit", "to": "submitted", "effect": "notify(approver)"},
    {"from": "approved", "on": "schedule", "to": "scheduled", "effect": "write(payments)"},
    {"from": "scheduled", "on": "pay", "to": "paid", "effect": "net(network)"},
    {"from": "scheduled", "on": "fail", "to": "failed", "effect": "notify(requester)"},
    {"from": "scheduled", "on": "cancel", "to": "cancelled", "effect": "notify(requester)"},
    {"from": "failed", "on": "retry", "to": "scheduled", "effect": "write(payments)"},
    {"from": "paid", "on": "reconcile", "to": "reconciled", "effect": "emit(audit)"}
  ],
  "artifacts": [
    {"path": "db/schema.sql#invoices", "kind": "SQL", "lines": 24, "desc": "invoices, payments, payment_events, audit_log"},
    {"path": "api/invoices/route.ts", "kind": "API", "lines": 85, "desc": "請求書の作成・一覧"},
    {"path": "api/invoices/[id]/route.ts", "kind": "API", "lines": 75, "desc": "承認・差し戻し・却下"},
    {"path": "api/payments/route.ts", "kind": "API", "lines": 80, "desc": "支払の予約・実行"},
    {"path": "app/(finance)/invoices/[id]/review.tsx", "kind": "UI", "lines": 95, "desc": "請求書の承認画面"},
    {"path": "app/(finance)/payments/page.tsx", "kind": "UI", "lines": 80, "desc": "支払一覧と実行"},
    {"path": "lib/invoice-payments.ts", "kind": "TS", "lines": 90, "desc": "状態遷移、支払、監査"},
    {"path": "tests/invoice-payments.test.ts", "kind": "TEST", "lines": 95, "desc": "承認・支払・監査のテスト"}
  ],
  "examples": ["examples/invoice_payment_policy.etsah"],
  "notes": [
    "銀行振込の実行、着金消込、会計仕訳、税区分はこのパターンに含めない。",
    "承認者と支払実行者の同一人物検査は実行時統制。契約層ではロールの分離だけを宣言する。",
    "max_amount は設定値であり、税法・会社規程の上限を言語に埋め込まない。金額との比較は実行時統制に委ねる。",
    "idempotency_key は実行時の二重支払い防止に使う。契約層では一意性を検査しない。"
  ],
  "provenance": {
    "author": "橋元 龍二",
    "date": "2026-12-19",
    "extracted_from": ["invoice", "approval", "refund"],
    "note": "請求書払いの契約層。銀行実行と会計処理は別。"
  }
}
```

## 8. 利用例

```etsah
# 請求書払い（情報フロー）: 請求書の PII は保存と承認者・起票者への通知まで。
# 銀行ネットワーク、支払レコード、監査ログには internal だけを流す。
app invoice_payment_flow
  stack nextjs, postgres
  freedom guided

  entity Vendor
    id: Id
    name: String @internal
    contact_email: Email @pii

  entity Invoice
    id: Id
    vendor: Vendor
    invoice_number: String @internal
    amount: Money @internal
    currency: String @internal
    issue_date: Date @internal
    due_date: Date @internal
    description: String @pii
    status: String @internal

  entity Payment
    id: Id
    invoice: Invoice
    amount: Money @internal
    scheduled_date: Date @internal
    status: String @internal
    idempotency_key: String @internal

  policy
    labels pii, internal
    sink write(invoices) accepts pii, internal
    sink write(payments) accepts internal
    sink net(bank) accepts internal
    sink spend(bank) accepts internal
    sink notify(finance_manager) accepts pii, internal
    sink notify(employee) accepts pii, internal
    sink emit(audit) accepts internal

  pattern invoice_payment Invoice
    entity: Invoice
    payment: Payment
    requester: employee
    approver: finance_manager
    payer: payment_operator
    network: bank
    max_amount: 1000000
```

## 9. 保証と未解決

| 種別 | 内容 |
|---|---|
| 保証 | `no pii to net(bank)` |
| 保証 | `no pii to spend(bank)` |
| 保証 | `no pii to write(payments)` |
| 保証 | `no pii to emit(audit)` |
| 保証 | `no pii to net(*)` |
| 未解決 | `max_amount` と `amount` の比較は契約層では強制しない |
| 未解決 | 承認者と支払実行者の同一人物検査は実行時 |
| 未解決 | 二重支払いの実行時防止、冪等キーの保存 |
| 未解決 | 銀行口座の実在確認、着金消込、会計仕訳、税区分 |
| 未解決 | 3-way match（発注・検収・請求） |

## 10. テスト計画

`tests/test_data_policy.py` に追加済みである。

1. 正例: `invoice_payment_policy.etsah` をビルドし、`complete: true`、`guarantees` に `no pii to net(bank)` と `no pii to emit(audit)` が入る。
2. fail closed: `net(bank)` が `pii` を受け入れるアプリは `E-POLICY`。
3. fail closed: `emit(audit)` が `pii` を受け入れるアプリは `E-POLICY`。
4. `payment` スロットを省略したアプリは `E-SLOT`。
5. `approver: *` は `E-SLOT`。
6. `max_amount: -1` は `E-SLOT`。
7. `security.json` の `sinks["net(bank)"].accepts` が `["internal"]` だけになる。
8. `sinks["spend(bank)"].accepts` が `["internal"]` だけになる。

## 11. 実装ファイル

- `patterns/registry/invoice_payment.json`
- `patterns/examples/invoice_payment_policy.etsah`
- `tests/test_data_policy.py`
- `tests/test_patterns.py`
- `patterns/PATTERNS.md`
- `docs/domain-coverage.md`（「未」から「済」へ）
- `CHANGELOG.md`
- `README.md`、`README.ja.md`、`llms.txt`、`AGENTS.md`（件数）
- `patterns/registry/index.json`（`python3 etsahc.py index` で再生成）

実装は 2026-12-19 に完了した。`python3 -m unittest discover -s tests` は603件成功し、`patterns/examples/invoice_payment_policy.etsah` のビルドは `complete: true`、`security.json` の保証は `no pii to net(bank)`、`no pii to spend(bank)`、`no pii to write(payments)`、`no pii to emit(audit)`、`no pii to net(*)` である。

## 12. 未決事項

1. `spend` をパターンの効果に含めるか。含めると `data_policy` の sink が増えるが、予算残高は保存しない。現案は含める。
2. 銀行口座を `secret` としてモデル化するか。現案は含めず、アプリ側で追加する。
3. `payer` を必須スロットにするか。現案は必須。承認と支払のロール分離を宣言できる。
4. `reconciled` を状態に含めるか。現案は含めるが、銀行明細との一致は検査しない。
5. `on_paid` を `notify` に限定するか。現案は custom または登録パターン。
