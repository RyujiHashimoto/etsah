# tax_filing 契約パターン設計

- 状態: 実装中（v0.1.0、2026-12-20）
- 日付: 2026-12-20
- 対象: Etsah のパターン層、`data_policy`、`security.json`
- 関連: [domain-coverage.md](../domain-coverage.md)、[PATTERNS.md](../../patterns/PATTERNS.md)、[invoice_payment 設計書](invoice-payment.md)

## 1. 目的

税務申告書の作成、承認、税務当局への提出、受理、拒否、修正申告、終了を一つの契約にする。財務の網羅マトリクスで「未」になっている「税務申告」を、専用のパターン、`data_policy`、ラベル付き例、テストで埋める。

次のものは含めない。

- 課税所得、税額、控除、税額控除、繰越欠損金の計算
- 税区分の妥当性、法令上の申告期限、電子署名の法的効力
- 税務当局の API 仕様、送信ファイル形式、受信 acknowledgment の解析
- 税務調査、更正、不服申立て、滞納処分
- 税額の支払、還付、納付書の作成
- 申告内容の会計基準・税務基準への適合性の判断
- 承認者と作成者の同一人物検査（実行時統制）

これらは実行時統制または専門家の確認事項として、`security.json` の `unresolved` またはドキュメントに残す。

## 2. ドメインモデル

| エンティティ | フィールド | 型 | ラベル | 用途 |
|---|---|---|---|---|
| `TaxAuthority` | `id` | `Id` | - | 税務当局の識別 |
| | `name` | `String` | `internal` | 当局名 |
| | `jurisdiction` | `String` | `internal` | 管轄。例: JP, US-CA |
| | `endpoint` | `String` | `internal` | 提出先の識別子 |
| `TaxFiling` | `id` | `Id` | - | 申告書の識別 |
| | `period` | `String` | `internal` | 対象期間。例: 2026, 2026-Q4 |
| | `tax_type` | `String` | `internal` | 税目。例: corporate_income, consumption, withholding |
| | `amount_due` | `Money` | `internal` | 申告上の税額。計算は別 |
| | `currency` | `String` | `internal` | 通貨 |
| | `due_date` | `Date` | `internal` | 申告期限。法令判断は別 |
| | `taxpayer_name` | `String` | `pii` | 納税者名 |
| | `tax_id` | `String` | `pii` | 納税者番号 |
| | `notes` | `String` | `pii` | 申告メモ。個人情報を含み得る |
| | `status` | `String` | `internal` | 状態 |
| `TaxSchedule` | `id` | `Id` | - | 申告内訳の識別 |
| | `filing` | `TaxFiling` | `internal` | 対象申告 |
| | `line_no` | `Int` | `internal` | 行番号 |
| | `account` | `String` | `internal` | 勘定科目・区分 |
| | `amount` | `Money` | `internal` | 金額 |
| | `memo` | `String` | `internal` | 内訳メモ |

`taxpayer_name` と `tax_id` を `pii` にするのは、税務当局への提出に必要な納税者識別情報だからである。`TaxSchedule` は金額と区分だけを持ち、個人情報を入れない。内訳に個人情報が必要な場合は、申告ヘッダー側に置くか、別のパターンに分ける。

## 3. スロット

| スロット | 型 | 必須 | 説明 |
|---|---|---|---|
| `entity` | `entity` | はい | 申告書エンティティ |
| `schedule` | `entity` | はい | 申告内訳。省略すると金額の流れが監査できない |
| `authority` | `entity` | はい | 税務当局エンティティ |
| `preparer` | `role` | はい | 申告書を作成するロール。例: `tax_accountant` |
| `approver` | `role` | はい | 申告書を承認するロール。例: `tax_manager`。`*` は不可 |
| `tax_type` | `string` | はい | 税目。例: `corporate_income` |
| `period` | `string` | はい | 対象期間。例: `2026` |
| `network` | `string` | はい | 提出先の識別子。例: `tax_authority` |
| `on_accepted` | `hook` | いいえ | 受理後の処理。支払・還付・保存は別 |

`tax_type` を enum にしないのは、税目が国・州・自治体で異なり、言語に法定区分を埋め込むと誤った前提を固定してしまうためである。値はアプリの設定とし、`desc` に例だけを示す。

`preparer` と `approver` を別の必須ロールにすることで、作成と承認の分離を宣言できる。ただし、同一人物が両方を兼ねていないことの検査は実行時統制である。

## 4. 効果

```text
read(filings)
read(schedules)
read(authorities)
write(filings)
write(schedules)
net(network)
notify(preparer)
notify(approver)
emit(audit)
```

`read(filings)` は申告書の取得、`read(schedules)` は内訳の取得、`read(authorities)` は提出先の取得、`write(filings)` は作成・承認・差し戻し・提出結果・修正の状態更新、`write(schedules)` は内訳の保存、`net(network)` は税務当局への提出、`notify(preparer)` は差し戻し・拒否の通知、`notify(approver)` は承認依頼、`emit(audit)` は承認・提出・受理・修正の監査である。

`net(network)` は提出の事実を表す契約効果であり、実際の HTTP 送信、電子署名、再送、タイムアウト処理は実行時統制に属する。

## 5. 状態遷移

| From | イベント | To | 効果 |
|---|---|---|---|
| `draft` | `prepare` | `prepared` | `notify(approver)` |
| `prepared` | `approve` | `approved` | `emit(audit)` |
| `prepared` | `return` | `draft` | `notify(preparer)` |
| `approved` | `submit` | `submitted` | `net(network)` |
| `submitted` | `accept` | `accepted` | `emit(audit)` |
| `submitted` | `reject` | `rejected` | `notify(preparer)` |
| `rejected` | `revise` | `draft` | `notify(preparer)` |
| `accepted` | `amend` | `amendment_submitted` | `net(network)` |
| `amendment_submitted` | `accept_amendment` | `amended` | `emit(audit)` |
| `amendment_submitted` | `reject_amendment` | `rejected` | `notify(preparer)` |
| `accepted` | `close` | `closed` | `emit(audit)` |
| `amended` | `close` | `closed` | `emit(audit)` |

`submitted` は「税務当局へ提出した」状態であり、受理を意味しない。`accepted` は当局の受理を記録した状態であり、申告内容の法的な正しさを保証しない。`amended` は修正申告が受理された状態であり、追徴税額の確定や支払を意味しない。

## 6. data_policy

```json
{
  "labels": ["pii", "internal"],
  "sources": {
    "entity": ["pii", "internal"],
    "schedule": ["internal"],
    "authority": ["internal"]
  },
  "sinks": {
    "write(filings)": {"accepts": ["pii", "internal"]},
    "write(schedules)": {"accepts": ["internal"]},
    "net(network)": {"accepts": ["pii", "internal"]},
    "notify(preparer)": {"accepts": ["pii", "internal"]},
    "notify(approver)": {"accepts": ["pii", "internal"]},
    "emit(audit)": {"accepts": ["internal"]}
  },
  "rejects": {}
}
```

この設計で期待する `security.json` の保証:

- `no pii to write(schedules)`
- `no pii to emit(audit)`

`write(filings)`、`net(network)`、`notify(preparer)`、`notify(approver)` は `pii` を受け入れる。税務当局への提出には納税者識別情報が必要であり、本人・担当者への通知にも申告内容の説明が必要だからである。したがって `no pii to net(*)` は主張しない。監査と申告内訳だけを `internal` に制限する。

## 7. registry 案

```json
{
  "name": "tax_filing",
  "version": "0.1.0",
  "intent": "税務申告書の作成、承認、税務当局への提出、受理、修正を契約にし、申告内訳と監査には internal だけを流す",
  "tags": ["tax", "filing", "tax_authority", "finance", "compliance", "税務申告", "申告", "税務当局", "法人税", "消費税"],
  "slots": {
    "entity": {"type": "entity", "required": true, "desc": "申告書エンティティ"},
    "schedule": {"type": "entity", "required": true, "desc": "申告内訳。省略すると金額の流れが監査できない"},
    "authority": {"type": "entity", "required": true, "desc": "税務当局エンティティ"},
    "preparer": {"type": "role", "required": true, "desc": "申告書を作成するロール"},
    "approver": {"type": "role", "required": true, "desc": "承認者のロール。* は不可"},
    "tax_type": {"type": "string", "required": true, "desc": "税目。例: corporate_income"},
    "period": {"type": "string", "required": true, "desc": "対象期間。例: 2026"},
    "network": {"type": "string", "required": true, "desc": "提出先。例: tax_authority"},
    "on_accepted": {"type": "hook", "required": false, "desc": "受理後の処理。支払・還付は別"}
  },
  "requires_fields": {
    "period": "String",
    "tax_type": "String",
    "amount_due": "Money",
    "due_date": "Date",
    "status": "String"
  },
  "bound_roles": ["preparer", "approver"],
  "effects": [
    "read(filings)",
    "read(schedules)",
    "read(authorities)",
    "write(filings)",
    "write(schedules)",
    "net(network)",
    "notify(preparer)",
    "notify(approver)",
    "emit(audit)"
  ],
  "data_policy": {
    "labels": ["pii", "internal"],
    "sources": {
      "entity": ["pii", "internal"],
      "schedule": ["internal"],
      "authority": ["internal"]
    },
    "sinks": {
      "write(filings)": {"accepts": ["pii", "internal"]},
      "write(schedules)": {"accepts": ["internal"]},
      "net(network)": {"accepts": ["pii", "internal"]},
      "notify(preparer)": {"accepts": ["pii", "internal"]},
      "notify(approver)": {"accepts": ["pii", "internal"]},
      "emit(audit)": {"accepts": ["internal"]}
    },
    "rejects": {}
  },
  "states": ["draft", "prepared", "approved", "submitted", "accepted", "rejected", "amendment_submitted", "amended", "closed"],
  "transitions": [
    {"from": "draft", "on": "prepare", "to": "prepared", "effect": "notify(approver)"},
    {"from": "prepared", "on": "approve", "to": "approved", "effect": "emit(audit)"},
    {"from": "prepared", "on": "return", "to": "draft", "effect": "notify(preparer)"},
    {"from": "approved", "on": "submit", "to": "submitted", "effect": "net(network)"},
    {"from": "submitted", "on": "accept", "to": "accepted", "effect": "emit(audit)"},
    {"from": "submitted", "on": "reject", "to": "rejected", "effect": "notify(preparer)"},
    {"from": "rejected", "on": "revise", "to": "draft", "effect": "notify(preparer)"},
    {"from": "accepted", "on": "amend", "to": "amendment_submitted", "effect": "net(network)"},
    {"from": "amendment_submitted", "on": "accept_amendment", "to": "amended", "effect": "emit(audit)"},
    {"from": "amendment_submitted", "on": "reject_amendment", "to": "rejected", "effect": "notify(preparer)"},
    {"from": "accepted", "on": "close", "to": "closed", "effect": "emit(audit)"},
    {"from": "amended", "on": "close", "to": "closed", "effect": "emit(audit)"}
  ],
  "artifacts": [
    {"path": "db/schema.sql#tax_filings", "kind": "SQL", "lines": 28, "desc": "tax_authorities, tax_filings, tax_schedules, filing_events, audit_log"},
    {"path": "api/tax/filings/route.ts", "kind": "API", "lines": 85, "desc": "申告書の作成・一覧"},
    {"path": "api/tax/filings/[id]/route.ts", "kind": "API", "lines": 85, "desc": "承認・提出・受理・拒否・修正"},
    {"path": "app/(finance)/tax/filings/[id]/page.tsx", "kind": "UI", "lines": 95, "desc": "申告書の処理画面"},
    {"path": "app/(finance)/tax/filings/page.tsx", "kind": "UI", "lines": 80, "desc": "申告書一覧"},
    {"path": "lib/tax-filings.ts", "kind": "TS", "lines": 100, "desc": "状態遷移、提出、受理、修正、監査"},
    {"path": "tests/tax-filings.test.ts", "kind": "TEST", "lines": 100, "desc": "作成・承認・提出・受理・修正のテスト"}
  ],
  "examples": ["examples/tax_filing_policy.etsah"],
  "notes": [
    "税額、課税所得、控除、税額控除、期限はアプリの設定値であり、このパターンは計算も法令判断もしない。",
    "net(network) は税務当局への提出を表す。実際の送信、電子署名、再送、タイムアウト処理は実行時統制。",
    "accepted は当局の受理を記録した状態であり、申告内容の法的な正しさを保証しない。",
    "申告内訳 write(schedules) と監査 emit(audit) は internal だけを受け付ける。",
    "税務当局への提出には納税者識別情報が必要なため、net(network) は pii を受け入れる。no pii to net(*) は主張しない。",
    "承認者と作成者の同一人物検査は実行時統制。契約層ではロールの分離だけを宣言する。"
  ],
  "provenance": {
    "author": "橋元 龍二",
    "date": "2026-12-20",
    "extracted_from": ["journal_entry", "invoice_payment", "approval"],
    "note": "税務申告の契約層。税額計算と法令判断は別。"
  }
}
```

## 8. 利用例

```text
app tax_filing_flow
  stack nextjs, postgres
  freedom guided

  entity TaxAuthority
    id: Id
    name: String @internal
    jurisdiction: String @internal
    endpoint: String @internal

  entity TaxFiling
    id: Id
    period: String @internal
    tax_type: String @internal
    amount_due: Money @internal
    currency: String @internal
    due_date: Date @internal
    taxpayer_name: String @pii
    tax_id: String @pii
    notes: String @pii
    status: String @internal

  entity TaxSchedule
    id: Id
    filing: TaxFiling
    line_no: Int @internal
    account: String @internal
    amount: Money @internal
    memo: String @internal

  policy
    labels pii, internal
    sink write(filings) accepts pii, internal
    sink write(schedules) accepts internal
    sink net(tax_authority) accepts pii, internal
    sink notify(tax_accountant) accepts pii, internal
    sink notify(tax_manager) accepts pii, internal
    sink emit(audit) accepts internal

  pattern tax_filing TaxFiling
    entity: TaxFiling
    schedule: TaxSchedule
    authority: TaxAuthority
    preparer: tax_accountant
    approver: tax_manager
    tax_type: corporate_income
    period: 2026
    network: tax_authority
```

## 9. 保証と未解決

`security.json` で期待する `guarantees`:

- `no pii to write(schedules)`
- `no pii to emit(audit)`

`unresolved` には次を残さない（すべて静的に検査できる想定）。

- ラベルのないアプリでは情報フロー検査をスキップする（既存の `data_policy` と同じ）。
- `custom` ブロックで申告書を組み立てる場合、その内部は `W-POLICY` として未解決に残る。

実行時統制として別に必要なもの:

- 税額計算、税区分、控除、期限の法令適合性
- 税務当局 API の認証、電子署名、再送、冪等性
- 承認者と作成者の同一人物検査
- 申告書の保存期間、WORM、改ざん防止
- 支払・還付・納付書

## 10. テスト計画

| テスト | 内容 |
|---|---|
| 正例 | `tax_filing_policy.etsah` が `complete: true`、`write(schedules)` と `emit(audit)` が `internal`、保証が2件 |
| 監査漏洩 | アプリの `emit(audit)` が `pii` を受け入れると `E-POLICY` |
| 内訳漏洩 | アプリの `write(schedules)` が `pii` を受け入れると `E-POLICY` |
| 提出先の欠落 | `authority` スロットを省略すると `E-SLOT` |
| ワイルドカード承認者 | `approver: *` は `E-SLOT` |
| 期間の欠落 | `period` フィールドがないと `E-FIELD` |
| 提出チャネルのラベル | `net(tax_authority)` が `internal` だけだと `E-POLICY`（`pii` が必要） |

## 11. 実装ファイル

- `patterns/registry/tax_filing.json`
- `patterns/examples/tax_filing_policy.etsah`
- `tests/test_data_policy.py`
- `tests/test_patterns.py`
- `patterns/PATTERNS.md`
- `docs/domain-coverage.md`
- `README.md`、`README.ja.md`、`llms.txt`、`AGENTS.md`
- `CHANGELOG.md`
- `patterns/registry/index.json`

## 12. 未決事項

- 税目を enum にするか。現時点では国ごとの差が大きいため string とする。
- 税務当局の受理 acknowledgment をエンティティとしてモデル化するか。現時点では `accepted` 状態と `emit(audit)` に留める。
- 支払・還付を `tax_payment` として分離するか。本パターンには含めない。
- 修正申告の理由コードを必須にするか。法域依存のため、現時点では `notes` に留める。
