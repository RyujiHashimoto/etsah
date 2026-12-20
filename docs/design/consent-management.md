# consent_management 契約パターン設計

- 状態: 実装中（v0.1.0、2026-12-20）
- 日付: 2026-12-20
- 対象: Etsah のパターン層、`data_policy`、`security.json`
- 関連: [domain-coverage.md](../domain-coverage.md)、[PATTERNS.md](../../patterns/PATTERNS.md)、[tax_filing 設計書](tax-filing.md)

## 1. 目的

個人データの同意について、同意依頼、付与、拒否、撤回、撤回確認、期限切れ、更新、終了を一つの契約にする。法務・コンプライアンスの網羅マトリクスで「未」になっている「同意管理」を、専用のパターン、`data_policy`、ラベル付き例、テストで埋める。

次のものは含めない。

- 同意が自由意思に基づくか、特定・明確・説明済みかという法的判断
- 同意文面の妥当性、年齢確認、代理同意、同意能力の判定
- 同意撤回後のデータ削除、処理停止、バックアップ削除
- 同意の目的外利用の検知、同意の版管理を超えるポリシー管理
- Cookie バナー、同意管理プラットフォーム（CMP）の UI 実装
- 第三者提供、越境移転、委託先管理
- 同意の証跡の WORM 保存、改ざん防止、保存期間
- 同意取得の年齢・地域別の法定要件

これらは実行時統制または専門家の確認事項として、`security.json` の `unresolved` またはドキュメントに残す。

## 2. ドメインモデル

| エンティティ | フィールド | 型 | ラベル | 用途 |
|---|---|---|---|---|
| `DataSubject` | `id` | `Id` | - | 本人の識別 |
| | `name` | `String` | `pii` | 氏名 |
| | `email` | `Email` | `pii` | 連絡先 |
| `ConsentPurpose` | `id` | `Id` | - | 目的の識別 |
| | `name` | `String` | `internal` | 目的名。例: marketing_email |
| | `version` | `String` | `internal` | 同意文面の版 |
| | `description` | `String` | `internal` | 目的の説明 |
| `Consent` | `id` | `Id` | - | 同意の識別 |
| | `purpose_key` | `String` | `internal` | 目的のキー |
| | `version` | `String` | `internal` | 同意した文面の版 |
| | `status` | `String` | `internal` | 状態 |
| | `granted_at` | `Date` | `internal` | 付与日 |
| | `expires_at` | `Date` | `internal` | 有効期限 |
| | `evidence` | `String` | `pii` | 同意時の証跡。IP アドレスや文面を含み得る |
| | `notes` | `String` | `pii` | 補足 |
| `ConsentEvent` | `id` | `Id` | - | イベントの識別 |
| | `consent` | `Consent` | `internal` | 対象同意 |
| | `event_type` | `String` | `internal` | grant, decline, withdraw, expire, renew |
| | `occurred_at` | `Date` | `internal` | 発生日 |
| | `actor` | `String` | `internal` | 実行者 |
| | `details` | `String` | `internal` | 監査用の詳細 |

`evidence` と `notes` を `pii` にするのは、同意の証跡に個人を識別できる情報が入り得るためである。`ConsentEvent` は監査用の履歴であり、個人情報を入れず、`internal` だけを持つ。

## 3. スロット

| スロット | 型 | 必須 | 説明 |
|---|---|---|---|
| `entity` | `entity` | はい | 同意エンティティ |
| `subject` | `entity` | はい | 本人エンティティ。省略すると本人特定のフローが監査できない |
| `subject_role` | `role` | はい | 本人への通知ロール。例: `data_subject`。`*` は不可 |
| `owner` | `role` | はい | 同意を管理するプライバシー責任者のロール。`*` は不可 |
| `purpose` | `entity` | はい | 同意目的エンティティ。目的限定を宣言する |
| `event` | `entity` | はい | 同意イベントの履歴。省略すると監査できない |
| `network` | `string` | はい | 本人への確認チャネル。例: `consent_portal` |
| `on_withdraw` | `hook` | いいえ | 撤回後の処理。削除・処理停止は別 |

`subject` と `subject_role` を分けるのは、`notify(subject)` がエンティティ名に解決されるのを避け、本人への通知をロールとして明示するためである。`purpose` を必須にすることで、同意の目的限定を契約に残す。

## 4. 効果

```text
read(consents)
read(events)
read(subjects)
read(purposes)
write(consents)
write(events)
net(network)
notify(subject_role)
notify(owner)
emit(audit)
```

`read(consents)` は同意の取得、`read(events)` は履歴の取得、`read(subjects)` は本人の取得、`read(purposes)` は目的の取得、`write(consents)` は同意状態の保存、`write(events)` は同意イベントの追記、`net(network)` は本人への確認・撤回受付の送信、`notify(subject_role)` は本人への依頼・更新通知、`notify(owner)` は拒否・期限切れの通知、`emit(audit)` は付与・撤回・期限切れの監査である。

`net(network)` は同意ポータルや確認メールの送信を表す契約効果であり、実際の配信、再送、リンクの失効処理は実行時統制に属する。

## 5. 状態遷移

| From | イベント | To | 効果 |
|---|---|---|---|
| `draft` | `request` | `requested` | `notify(subject_role)` |
| `requested` | `grant` | `granted` | `write(events)` |
| `requested` | `decline` | `declined` | `notify(owner)` |
| `granted` | `withdraw` | `withdrawn` | `write(events)` |
| `withdrawn` | `confirm` | `withdrawal_confirmed` | `net(network)` |
| `granted` | `expire` | `expired` | `emit(audit)` |
| `granted` | `renew` | `requested` | `notify(subject_role)` |
| `expired` | `renew` | `requested` | `notify(subject_role)` |
| `withdrawal_confirmed` | `close` | `closed` | `emit(audit)` |
| `declined` | `close` | `closed` | `emit(audit)` |
| `expired` | `close` | `closed` | `emit(audit)` |

`granted` は同意が記録された状態であり、同意が法的に有効であることを保証しない。`withdrawn` は撤回の意思が記録された状態であり、後続の処理停止や削除を意味しない。`withdrawal_confirmed` は本人への確認送信が完了した状態である。

## 6. data_policy

```json
{
  "labels": ["pii", "internal"],
  "sources": {
    "entity": ["pii", "internal"],
    "subject": ["pii", "internal"],
    "purpose": ["internal"],
    "event": ["internal"]
  },
  "sinks": {
    "write(consents)": {"accepts": ["pii", "internal"]},
    "write(events)": {"accepts": ["internal"]},
    "net(network)": {"accepts": ["pii", "internal"]},
    "notify(subject_role)": {"accepts": ["pii", "internal"]},
    "notify(owner)": {"accepts": ["pii", "internal"]},
    "emit(audit)": {"accepts": ["internal"]}
  },
  "rejects": {}
}
```

この設計で期待する `security.json` の保証:

- `no pii to write(events)`
- `no pii to emit(audit)`

`write(consents)`、`net(network)`、`notify(subject_role)`、`notify(owner)` は `pii` を受け入れる。本人への確認と同意記録には個人情報が必要だからである。したがって `no pii to net(*)` は主張しない。監査とイベント履歴だけを `internal` に制限する。

## 7. registry 案

```json
{
  "name": "consent_management",
  "version": "0.1.0",
  "intent": "同意の依頼、付与、拒否、撤回、期限切れ、更新を契約にし、同意イベントと監査には internal だけを流す",
  "tags": ["consent", "privacy", "gdpr", "compliance", "legal", "同意", "同意管理", "撤回", "個人情報"],
  "slots": {
    "entity": {"type": "entity", "required": true, "desc": "同意エンティティ"},
    "subject": {"type": "entity", "required": true, "desc": "本人エンティティ"},
    "subject_role": {"type": "role", "required": true, "desc": "本人への通知ロール。* は不可"},
    "owner": {"type": "role", "required": true, "desc": "同意を管理する責任者。* は不可"},
    "purpose": {"type": "entity", "required": true, "desc": "同意目的エンティティ"},
    "event": {"type": "entity", "required": true, "desc": "同意イベントの履歴"},
    "network": {"type": "string", "required": true, "desc": "本人への確認チャネル。例: consent_portal"},
    "on_withdraw": {"type": "hook", "required": false, "desc": "撤回後の処理。削除・処理停止は別"}
  },
  "requires_fields": {
    "status": "String",
    "granted_at": "Date",
    "expires_at": "Date",
    "version": "String",
    "purpose_key": "String"
  },
  "bound_roles": ["subject_role", "owner"],
  "effects": [
    "read(consents)",
    "read(events)",
    "read(subjects)",
    "read(purposes)",
    "write(consents)",
    "write(events)",
    "net(network)",
    "notify(subject_role)",
    "notify(owner)",
    "emit(audit)"
  ],
  "data_policy": {
    "labels": ["pii", "internal"],
    "sources": {
      "entity": ["pii", "internal"],
      "subject": ["pii", "internal"],
      "purpose": ["internal"],
      "event": ["internal"]
    },
    "sinks": {
      "write(consents)": {"accepts": ["pii", "internal"]},
      "write(events)": {"accepts": ["internal"]},
      "net(network)": {"accepts": ["pii", "internal"]},
      "notify(subject_role)": {"accepts": ["pii", "internal"]},
      "notify(owner)": {"accepts": ["pii", "internal"]},
      "emit(audit)": {"accepts": ["internal"]}
    },
    "rejects": {}
  },
  "states": ["draft", "requested", "granted", "declined", "withdrawn", "withdrawal_confirmed", "expired", "closed"],
  "transitions": [
    {"from": "draft", "on": "request", "to": "requested", "effect": "notify(subject_role)"},
    {"from": "requested", "on": "grant", "to": "granted", "effect": "write(events)"},
    {"from": "requested", "on": "decline", "to": "declined", "effect": "notify(owner)"},
    {"from": "granted", "on": "withdraw", "to": "withdrawn", "effect": "write(events)"},
    {"from": "withdrawn", "on": "confirm", "to": "withdrawal_confirmed", "effect": "net(network)"},
    {"from": "granted", "on": "expire", "to": "expired", "effect": "emit(audit)"},
    {"from": "granted", "on": "renew", "to": "requested", "effect": "notify(subject_role)"},
    {"from": "expired", "on": "renew", "to": "requested", "effect": "notify(subject_role)"},
    {"from": "withdrawal_confirmed", "on": "close", "to": "closed", "effect": "emit(audit)"},
    {"from": "declined", "on": "close", "to": "closed", "effect": "emit(audit)"},
    {"from": "expired", "on": "close", "to": "closed", "effect": "emit(audit)"}
  ],
  "artifacts": [
    {"path": "db/schema.sql#consents", "kind": "SQL", "lines": 28, "desc": "data_subjects, consent_purposes, consents, consent_events, audit_log"},
    {"path": "api/privacy/consents/route.ts", "kind": "API", "lines": 85, "desc": "同意の依頼・一覧"},
    {"path": "api/privacy/consents/[id]/route.ts", "kind": "API", "lines": 85, "desc": "付与・拒否・撤回・更新"},
    {"path": "app/(privacy)/consents/[id]/page.tsx", "kind": "UI", "lines": 95, "desc": "同意の処理画面"},
    {"path": "app/(privacy)/consents/page.tsx", "kind": "UI", "lines": 80, "desc": "同意一覧"},
    {"path": "lib/consents.ts", "kind": "TS", "lines": 100, "desc": "状態遷移、同意イベント、監査"},
    {"path": "tests/consents.test.ts", "kind": "TEST", "lines": 100, "desc": "依頼・付与・撤回・期限切れのテスト"}
  ],
  "examples": ["examples/consent_management_policy.etsah"],
  "notes": [
    "同意が法的に有効か、自由意思か、説明が十分かは判定しない。専門家の確認が必要である。",
    "同意撤回後の処理停止、削除、バックアップ削除は実行時統制。on_withdraw はフックの宣言だけ。",
    "同意イベント write(events) と監査 emit(audit) は internal だけを受け付ける。",
    "本人への確認チャネル net(network) は pii を受け入れる。no pii to net(*) は主張しない。",
    "同意の証跡、IP アドレス、文面の保存期間と WORM は別。",
    "同意の版管理は purpose と consent の version で表現するが、文面の差分管理は別。"
  ],
  "provenance": {
    "author": "橋元 龍二",
    "date": "2026-12-20",
    "extracted_from": ["data_subject_request", "auth", "notify"],
    "note": "同意管理の契約層。法的有効性と撤回後の削除は別。"
  }
}
```

## 8. 利用例

```text
app consent_management_flow
  stack nextjs, postgres
  freedom guided

  entity DataSubject
    id: Id
    name: String @pii
    email: Email @pii

  entity ConsentPurpose
    id: Id
    name: String @internal
    version: String @internal
    description: String @internal

  entity Consent
    id: Id
    purpose_key: String @internal
    version: String @internal
    status: String @internal
    granted_at: Date @internal
    expires_at: Date @internal
    evidence: String @pii
    notes: String @pii

  entity ConsentEvent
    id: Id
    consent: Consent
    event_type: String @internal
    occurred_at: Date @internal
    actor: String @internal
    details: String @internal

  policy
    labels pii, internal
    sink write(consents) accepts pii, internal
    sink write(events) accepts internal
    sink net(consent_portal) accepts pii, internal
    sink notify(data_subject) accepts pii, internal
    sink notify(privacy_owner) accepts pii, internal
    sink emit(audit) accepts internal

  pattern consent_management Consent
    entity: Consent
    subject: DataSubject
    subject_role: data_subject
    owner: privacy_owner
    purpose: ConsentPurpose
    event: ConsentEvent
    network: consent_portal
```

## 9. 保証と未解決

`security.json` で期待する `guarantees`:

- `no pii to write(events)`
- `no pii to emit(audit)`

`unresolved` には次を残さない（すべて静的に検査できる想定）。

- ラベルのないアプリでは情報フロー検査をスキップする（既存の `data_policy` と同じ）。
- `custom` ブロックで同意文面を組み立てる場合、その内部は `W-POLICY` として未解決に残る。

実行時統制として別に必要なもの:

- 同意の法的有効性、自由意思、説明の十分性、年齢確認
- 同意撤回後の処理停止、削除、バックアップ削除
- 同意文面の配信、リンクの失効、再送、冪等性
- 同意証跡の保存期間、WORM、改ざん防止
- 第三者提供、越境移転、委託先管理
- 同意の版と実際に処理した版の突合

## 10. テスト計画

| テスト | 内容 |
|---|---|
| 正例 | `consent_management_policy.etsah` が `complete: true`、`write(events)` と `emit(audit)` が `internal`、保証が2件 |
| イベント漏洩 | アプリの `write(events)` が `pii` を受け入れると `E-POLICY` |
| 監査漏洩 | アプリの `emit(audit)` が `pii` を受け入れると `E-POLICY` |
| 確認チャネルのラベル | `net(consent_portal)` が `internal` だけだと `E-POLICY`（`pii` が必要） |
| 本人エンティティの欠落 | `subject` スロットを省略すると `E-SLOT` |
| ワイルドカード責任者 | `owner: *` は `E-SLOT` |
| 版の欠落 | `version` フィールドがないと `E-FIELD` |

## 11. 実装ファイル

- `patterns/registry/consent_management.json`
- `patterns/examples/consent_management_policy.etsah`
- `tests/test_data_policy.py`
- `tests/test_patterns.py`
- `patterns/PATTERNS.md`
- `docs/domain-coverage.md`
- `README.md`、`README.ja.md`、`llms.txt`、`AGENTS.md`
- `CHANGELOG.md`
- `patterns/registry/index.json`

## 12. 未決事項

- 同意の証跡を `evidence` に文字列で持つか、別エンティティにするか。現時点では文字列とし、内容の検証はしない。
- 同意の版を `version` で持つが、文面の差分管理は別パターンとする。
- 同意撤回後の処理停止を `on_withdraw` フックにするか、別パターンにするか。現時点ではフックの宣言だけ。
- 年齢確認・代理同意を専用パターンにするか。法域依存のため、現時点では対象外。
