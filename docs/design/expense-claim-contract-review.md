# expense_claim / contract_review 契約パターン設計案

- 状態: 実装済み（`expense_claim` / `contract_review`）
- 日付: 2026-12-17
- 対象: Etsah のパターン層、`data_policy`、`security.json`
- 関連: [domain-coverage.md](../domain-coverage.md)、[PATTERNS.md](../../patterns/PATTERNS.md)、[information-flow.md](../information-flow.md)

## 1. 目的

財務・法務の網羅マトリクスで「半」または「未」になっている次の2業務に、専用の契約パターンを追加する。

| パターン | 業務 | 現在の状態 | この設計で埋めるもの |
|---|---|---|---|
| `expense_claim` | 経費の申請・承認・差し戻し・監査 | `approval` + `crud` の組み合わせで「半」 | 経費専用のスロット、状態遷移、`data_policy`、ラベル付き例 |
| `contract_review` | 契約の法務レビュー・承認・監査 | 専用パターンなしで「未」 | `privileged` ラベル、法務ロール、所有者への共有制限、`data_policy` |

どちらも「契約層」の設計であり、次のものは含めない。

- 経費の銀行振込、会計仕訳、税区分の判定
- 契約の電子署名、条文の法的妥当性、秘密保持特権の成否
- 承認者と申請者の同一人物検査、予算残高の実行時カウンタ
- 監査ログのWORM保存、保存期間、リーガルホールドの実行

これらは実行時統制または専門家の確認事項として、`security.json` の `unresolved` またはドキュメントに残す。

## 2. 共通設計

### 2.1 契約層に置くもの

パターンは、業務アプリの完全な実装ではなく、AIエージェントが守る「宣言された境界」を定義する。

- どのエンティティを読むか
- どの効果（`write`、`notify`、`emit`）を起こすか
- 誰が承認するか
- どのラベルがどの sink に流れてよいか
- どの状態遷移で、どの効果が起きるか

### 2.2 `data_policy` の原則

`patterns/etsahc.py` の検証規則に合わせる。

1. `labels` はパターンが使うラベルをすべて宣言する。
2. `sources` には、必須の `entity` スロットをすべて入れる。必須エンティティが漏れると `E-POLICY`。
3. `sinks` は具体的な効果名だけを書く。`net(*)` のようなワイルドカードは `sinks` に書けない。
4. `read(...)` は sink にできない。`read` は `_data_policy_covers_effect` で自動的に許される。
5. すべての非 `read` 効果に、具体的な `sinks` ルールを置く。抜けると `E-POLICY`。
6. ワイルドカードの拒否は `rejects` にだけ書く。例: `"net(*)": ["privileged", "pii"]`。
7. ラベル付きアプリで `data_policy` のないパターンを使うと fail closed（`E-POLICY`）。

### 2.3 `security.json` で保証するもの

`security.json` の `guarantees` は、実際にそのフローが運ぶラベルと、そのフローが使う sink の組だけを対象にする。設計では次の形式の保証を狙う。

- `no pii to emit(audit)`
- `no privileged to emit(audit)`
- `no privileged to notify(contract_owner)`
- `no privileged to net(*)`（`net` sink を追加した場合）

`complete: true` は「静的に検証できた」という意味であり、実行時に承認・予算・監査保存まで強制したという意味ではない。この区別を設計と例のコメントに明記する。

### 2.4 状態遷移の共通形

どちらも `approval` パターンと同じ「申請 → 承認待ち → 承認 / 差し戻し / 却下」を使う。違いは、対象と承認者、そして承認後に起きる効果である。

- 承認者スロットは `role` 必須。`*` は `E-SLOT` で拒否する。
- 承認そのものは `emit(audit)` に残す。
- 差し戻し・却下は申請者への `notify` に残す。
- 承認後の業務処理（振込、契約発効など）は別パターンに委ねる。

### 2.5 設計スケッチの検証結果

この設計案の `.etsah` 例と registry は main に実装され、`python3 etsahc.py build` とテストで検証している。

| パターン | `complete` | `guarantees` | `unresolved` |
|---|---|---|---|
| `expense_claim` | `true` | `no pii to emit(audit)` | `[]` |
| `contract_review` | `true` | `no pii to emit(audit)`, `no pii to net(*)`, `no privileged to emit(audit)`, `no privileged to net(*)`, `no privileged to notify(contract_owner)` | `[]` |

`contract_review` の `net(*)` は、実際の `net` 効果がなくても wildcard の拒否として `security.json` に記録される。将来 `net(email)` などを追加したときに効く防御であり、現時点で外部送信を検査したという意味ではない。

## 3. `expense_claim`

### 3.1 目的と非目標

経費の申請、承認、差し戻し、承認後の精算依頼を一つの契約にする。領収書の画像内容、税区分、勘定科目の妥当性は検査しない。

非目標:

- 銀行振込の実行（`invoice_payment` または `net(bank)` を持つ別パターン）
- 仕訳の借方・貸方（`journal_entry`）
- 経費規程の金額上限の法的判断
- 領収書ファイルの真正性・OCR結果の検証

### 3.2 ドメインモデル

| エンティティ | フィールド | 型 | ラベル | 用途 |
|---|---|---|---|---|
| `Employee` | `id` | `Id` | - | 申請者・承認者の識別 |
| | `name` | `String` | `pii` | 氏名 |
| | `email` | `String` | `pii` | 通知先 |
| | `department` | `String` | `internal` | 所属 |
| `ExpenseClaim` | `id` | `Id` | - | 経費申請の識別 |
| | `applicant` | `Employee` | `pii` | 申請者 |
| | `amount` | `Money` | `internal` | 金額。通貨は別フィールド |
| | `currency` | `String` | `internal` | 通貨 |
| | `category` | `String` | `internal` | 経費区分 |
| | `expense_date` | `Date` | `internal` | 利用日 |
| | `merchant` | `String` | `internal` | 支払先 |
| | `receipt_url` | `String` | `pii` | 領収書。個人情報を含み得る |
| | `note` | `String` | `pii` | 自由記述 |
| | `status` | `String` | `internal` | 状態 |
| | `submitted_at` | `Date` | `internal` | 提出日 |
| | `approved_at` | `Date` | `internal` | 承認日 |

`amount` を `internal` にするのは、金額そのものは個人情報ではないが、社外に出さない内部情報だからである。`receipt_url` と `note` は `pii` とする。領収書にカード番号などが写る場合は、アプリ側で `secret` を追加し、`net(*)` の拒否を強める。

### 3.3 スロット

| スロット | 型 | 必須 | 説明 |
|---|---|---|---|
| `entity` | `entity` | はい | 経費申請エンティティ |
| `applicant` | `role` | はい | 申請者のロール。例: `employee` |
| `approver` | `role` | はい | 承認者のロール。例: `finance_manager`。`*` は不可 |
| `max_amount` | `rate` | いいえ | 警告に使う設定値。法的上限ではない。負数は不可 |
| `receipt_required` | `enum` | いいえ | `yes` / `no`。既定は `yes`。ファイルの実在検査ではない |
| `on_approved` | `hook` | いいえ | 承認後の処理。例: `reimburse`。振込自体は別パターン |

`max_amount` は `rate` 型の数値として扱う。Etsah には金額リテラルの専用型がないため、実装時は「設定値であって法的上限ではない」と `notes` に明記する。`amount <= max_amount` のクロスフィールド検査は、現在の `constraints` がスロット同士の比較しかできないため、このパターンでは行わない。アプリ側の `pre` 条件または実行時統制に委ねる。

### 3.4 効果

```text
read(expenses)
write(expenses)
notify(approver)
notify(applicant)
emit(audit)
```

`read(expenses)` は経費の取得、`write(expenses)` は申請・状態更新、`notify(approver)` は承認依頼、`notify(applicant)` は差し戻し・却下の通知、`emit(audit)` は承認・精算の監査である。

`net(bank)` と `spend` はこのパターンに含めない。振込を追加する場合は、`invoice_payment` または `approval_gate` と組み合わせ、`net(bank)` の sink を `internal` だけにする。`invoice_payment` が持つのは支払の契約層であり、銀行 API の実行は含まない。

### 3.5 状態遷移

| From | イベント | To | 効果 |
|---|---|---|---|
| `draft` | `submit` | `submitted` | `notify(approver)` |
| `submitted` | `approve` | `approved` | `emit(audit)` |
| `submitted` | `return` | `returned` | `notify(applicant)` |
| `submitted` | `reject` | `rejected` | `notify(applicant)` |
| `returned` | `resubmit` | `submitted` | `notify(approver)` |
| `approved` | `reimburse` | `reimbursed` | `emit(audit)` |

`reimbursed` は「精算依頼を記録した」状態であり、銀行振込の完了を意味しない。支払の契約層は `invoice_payment` が持ち、銀行 API の実行と着金消込は実行時統制に委ねる。

### 3.6 `data_policy`

```json
{
  "labels": ["pii", "internal"],
  "sources": {
    "entity": ["pii", "internal"]
  },
  "sinks": {
    "write(expenses)": {"accepts": ["pii", "internal"]},
    "notify(approver)": {"accepts": ["pii", "internal"]},
    "notify(applicant)": {"accepts": ["pii", "internal"]},
    "emit(audit)": {"accepts": ["internal"]}
  },
  "rejects": {}
}
```

この設計で期待する `security.json` の保証:

- `no pii to emit(audit)`

`write(expenses)` と `notify(approver)` / `notify(applicant)` は `pii` を受け入れる。監査だけが `internal` に限定される。領収書の `pii` が監査ログに流れると `E-IFLOW-SINK` / `E-POLICY` になり、`complete: true` にはならない。

### 3.7 registry 案

```json
{
  "name": "expense_claim",
  "version": "0.1.0",
  "intent": "経費の申請、承認、差し戻し、承認後の精算依頼を契約にし、監査には internal だけを流す",
  "tags": ["expense", "finance", "approval", "経費", "監査"],
  "slots": {
    "entity": {"type": "entity", "required": true, "desc": "経費申請エンティティ"},
    "applicant": {"type": "role", "required": true, "desc": "申請者のロール"},
    "approver": {"type": "role", "required": true, "desc": "承認者のロール。* は不可"},
    "max_amount": {"type": "rate", "required": false, "desc": "警告に使う設定値。法的上限ではない"},
    "receipt_required": {
      "type": "enum",
      "values": ["yes", "no"],
      "required": false,
      "default": "yes",
      "desc": "領収書の添付を要求するか。ファイルの実在検査ではない"
    },
    "on_approved": {"type": "hook", "required": false, "desc": "承認後の処理。振込は別パターン"}
  },
  "requires_fields": {
    "amount": "Money",
    "status": "String",
    "receipt_url": "String"
  },
  "bound_roles": ["applicant", "approver"],
  "effects": [
    "read(expenses)",
    "write(expenses)",
    "notify(approver)",
    "notify(applicant)",
    "emit(audit)"
  ],
  "data_policy": {
    "labels": ["pii", "internal"],
    "sources": {"entity": ["pii", "internal"]},
    "sinks": {
      "write(expenses)": {"accepts": ["pii", "internal"]},
      "notify(approver)": {"accepts": ["pii", "internal"]},
      "notify(applicant)": {"accepts": ["pii", "internal"]},
      "emit(audit)": {"accepts": ["internal"]}
    },
    "rejects": {}
  },
  "states": ["draft", "submitted", "approved", "returned", "rejected", "reimbursed"],
  "transitions": [
    {"from": "draft", "on": "submit", "to": "submitted", "effect": "notify(approver)"},
    {"from": "submitted", "on": "approve", "to": "approved", "effect": "emit(audit)"},
    {"from": "submitted", "on": "return", "to": "returned", "effect": "notify(applicant)"},
    {"from": "submitted", "on": "reject", "to": "rejected", "effect": "notify(applicant)"},
    {"from": "returned", "on": "resubmit", "to": "submitted", "effect": "notify(approver)"},
    {"from": "approved", "on": "reimburse", "to": "reimbursed", "effect": "emit(audit)"}
  ],
  "artifacts": [
    {"path": "api/expenses/route.ts", "kind": "API", "lines": 80, "desc": "経費の作成・一覧"},
    {"path": "app/(employee)/expenses/page.tsx", "kind": "UI", "lines": 90, "desc": "申請画面"},
    {"path": "app/(finance)/expenses/[id]/review.tsx", "kind": "UI", "lines": 70, "desc": "承認・差し戻し画面"},
    {"path": "lib/expenses.ts", "kind": "TS", "lines": 80, "desc": "状態遷移、承認、監査"},
    {"path": "tests/expenses.test.ts", "kind": "TEST", "lines": 80, "desc": "申請・承認・監査のテスト"}
  ],
  "examples": ["examples/expense_claim_policy.etsah"],
  "notes": [
    "承認者と申請者の同一人物検査は実行時統制。契約層ではロールの分離だけを宣言する。",
    "max_amount は設定値であり、税法・会社規程の上限を言語に埋め込まない。",
    "reimbursed は精算依頼の記録であり、銀行振込の完了ではない。"
  ],
  "provenance": {
    "author": "橋元 龍二",
    "date": "2026-12-17",
    "extracted_from": ["expense", "approval"],
    "note": "経費精算の契約層。会計処理と振込は別パターン。"
  }
}
```

### 3.8 利用例（設計スケッチ）

```etsah
# 経費精算（情報フロー）: 申請者・領収書の PII は保存と承認者・本人への通知まで。
# 監査ログには internal だけを流す。
app expense_claim_flow
  stack nextjs, postgres
  freedom guided

  entity Employee
    id: Id
    name: String @pii
    email: String @pii
    department: String @internal

  entity ExpenseClaim
    id: Id
    applicant: Employee
    amount: Money @internal
    currency: String @internal
    category: String @internal
    expense_date: Date @internal
    merchant: String @internal
    receipt_url: String @pii
    note: String @pii
    status: String @internal
    submitted_at: Date @internal
    approved_at: Date @internal

  policy
    labels pii, internal
    sink write(expenses) accepts pii, internal
    sink notify(finance_manager) accepts pii, internal
    sink notify(employee) accepts pii, internal
    sink emit(audit) accepts internal

  pattern expense_claim ExpenseClaim
    entity: ExpenseClaim
    applicant: employee
    approver: finance_manager
    max_amount: 100000
    receipt_required: yes
```

試作では `etsahc build` で `complete: true` と `no pii to emit(audit)` を確認済み。実装時も同じ出力を確認する。`applicant` / `approver` のロールが `auth.roles` にない場合は、`bound_roles` により `E-SLOT` にする（`auth` を使う場合）。

### 3.9 保証と未解決

| 種別 | 内容 |
|---|---|
| 保証 | `no pii to emit(audit)` |
| 保証 | 承認者・申請者への通知は `pii` を受け入れるが、監査には流さない |
| 未解決 | `max_amount` と `amount` の比較は契約層では強制しない |
| 未解決 | 領収書ファイルの実在・内容・改ざん検査はしない |
| 未解決 | 申請者と承認者の同一人物検査は実行時 |
| 未解決 | 振込・会計仕訳・税区分は別パターンまたは専門家の確認 |

### 3.10 テスト計画

`tests/test_data_policy.py` に追加する。

1. 正例: `expense_claim_policy.etsah` をビルドし、`complete: true`、`guarantees` に `no pii to emit(audit)` が入る。
2. fail closed: `emit(audit)` が `pii` を受け入れるアプリは `E-POLICY` または `E-IFLOW-SINK` で失敗する。
3. fail closed: `data_policy` のない `expense_claim` をラベル付きアプリで使うと `E-POLICY`。
4. `approver: *` は `E-SLOT`。
5. `receipt_url` の `pii` を `emit(audit)` に流すと失敗する。
6. `receipt_url` の `pii` を `notify(applicant)` に流すのは成功する。
7. `max_amount: -1` は `E-SLOT` または制約エラー。
8. `security.json` の `sinks["emit(audit)"].accepts` が `["internal"]` だけになる。

### 3.11 実装ファイル

- `patterns/registry/expense_claim.json`
- `patterns/examples/expense_claim_policy.etsah`
- `tests/test_data_policy.py`
- `patterns/PATTERNS.md`（`expense_claim` の段落）
- `CHANGELOG.md`
- `docs/domain-coverage.md`（状態を「半」から「済」へ）
- `patterns/registry/index.json`（`python3 etsahc.py index` で再生成）

## 4. `contract_review`

### 4.1 目的と非目標

契約の法務レビューを起票し、レビュー本文を `privileged` として法務内に保持し、承認・差し戻し・監査を行う。契約の業務承認、電子署名、条文の法的妥当性は含めない。

非目標:

- 契約書の条文が法的に有効かの判断
- 電子署名・締結・相手方への送信
- 秘密保持特権の成否の判断
- 契約の業務承認（`approval` / `approval_gate` と組み合わせる）
- 保存期間・リーガルホールド（`legal_hold` と組み合わせる）

### 4.2 ドメインモデル

| エンティティ | フィールド | 型 | ラベル | 用途 |
|---|---|---|---|---|
| `Contract` | `id` | `Id` | - | 契約の識別 |
| | `title` | `String` | `internal` | 契約名 |
| | `counterparty` | `String` | `internal` | 相手方 |
| | `contact_email` | `String` | `pii` | 相手方の連絡先 |
| | `value` | `Money` | `internal` | 契約金額 |
| | `start_date` | `Date` | `internal` | 開始日 |
| | `end_date` | `Date` | `internal` | 終了日 |
| | `status` | `String` | `internal` | 状態 |
| | `version` | `Int` | `internal` | 版 |
| `ContractReview` | `id` | `Id` | - | レビューの識別 |
| | `contract` | `Contract` | `internal` | 対象契約 |
| | `reviewer` | `String` | `pii` | 法務担当者 |
| | `review_body` | `String` | `privileged` | 法務意見・条項分析 |
| | `comments` | `String` | `privileged` | 内部コメント |
| | `decision` | `String` | `internal` | 承認・差し戻し・却下 |
| | `reviewed_at` | `Date` | `internal` | レビュー日 |

`privileged` は「法務レビューの本文・内部意見」を表すアプリ宣言のラベルであり、法的な秘匿特権の成立をEtsahが判定するものではない。ラベルの付与はアプリの分類責任である。

### 4.3 スロット

| スロット | 型 | 必須 | 説明 |
|---|---|---|---|
| `entity` | `entity` | はい | 契約エンティティ |
| `review` | `entity` | はい | 契約レビューエンティティ |
| `reviewer` | `role` | はい | 法務レビュアーのロール。例: `legal_reviewer` |
| `owner` | `role` | はい | 契約所有者のロール。例: `contract_owner` |
| `on_approved` | `hook` | いいえ | 承認後の処理。業務承認は `approval` に委ねる |

`review` を必須エンティティにすることで、`data_policy.sources` に `review` のラベル（`privileged`）を必ず入れる。`review` を省略可能にすると、レビュー本文のラベルがフローに入らず、`no privileged to emit(audit)` を誤って保証する危険がある。

### 4.4 効果

```text
read(contracts)
read(reviews)
write(reviews)
notify(legal)
notify(owner)
emit(audit)
```

`read(contracts)` は契約の取得、`read(reviews)` はレビュー履歴の取得、`write(reviews)` はレビュー結果の保存、`notify(legal)` は法務へのレビュー依頼、`notify(owner)` は所有者への差し戻し・承認通知、`emit(audit)` は承認・却下の監査である。

### 4.5 状態遷移

| From | イベント | To | 効果 |
|---|---|---|---|
| `draft` | `submit` | `in_review` | `notify(legal)` |
| `in_review` | `request_changes` | `changes_requested` | `notify(owner)` |
| `in_review` | `approve` | `approved` | `emit(audit)` |
| `in_review` | `reject` | `rejected` | `notify(owner)` |
| `changes_requested` | `resubmit` | `in_review` | `notify(legal)` |
| `approved` | `supersede` | `superseded` | `emit(audit)` |

`approved` は法務レビューの承認であり、契約の締結・業務承認ではない。契約の発効は `approval` または `approval_gate` と組み合わせる。

### 4.6 `data_policy`

```json
{
  "labels": ["pii", "internal", "privileged"],
  "sources": {
    "entity": ["pii", "internal"],
    "review": ["privileged", "pii", "internal"]
  },
  "sinks": {
    "write(reviews)": {"accepts": ["privileged", "pii", "internal"]},
    "notify(legal)": {"accepts": ["privileged", "pii", "internal"]},
    "notify(owner)": {"accepts": ["pii", "internal"]},
    "emit(audit)": {"accepts": ["internal"]}
  },
  "rejects": {
    "net(*)": ["privileged", "pii"]
  }
}
```

この設計で期待する `security.json` の保証:

- `no privileged to emit(audit)`
- `no pii to emit(audit)`
- `no privileged to notify(contract_owner)`
- `no privileged to net(*)` / `no pii to net(*)`（`net` sink を追加した場合）

`write(reviews)` と `notify(legal)` は `privileged` を受け入れる。法務レビューの本文は法務チーム内に保存・共有できるが、所有者への通知と監査ログにはそのまま流せない。`net(*)` の拒否は、将来 `net(email)` などを追加したときの防御である。

### 4.7 `declassify` の設計

`notify(owner)` に `privileged` を流す必要がある場合は、アプリの `policy` で明示的に `declassify` を宣言する。

```etsah
policy
  labels pii, internal, privileged
  sink write(reviews) accepts privileged, pii, internal
  sink notify(legal) accepts privileged, pii, internal
  sink notify(contract_owner) accepts pii, internal
  sink emit(audit) accepts internal
  declassify privileged in share_summary require role legal_reviewer
```

`share_summary` は、レビュー本文を要約・マスクして所有者へ共有する flow である。

```etsah
flow share_summary(review_id: Id) -> Bool
  doc "法務レビュアーが privileged を落として所有者向け要約を送る"
  eff read(reviews), notify(owner), emit(audit)
  let review = reviews.get(review_id)
  let summary = declassify(review.review_body, privileged, "所有者向けに要約し、法務意見を除く")
  return notify_owner(summary)
```

設計上の原則:

- パターン側で自動 `declassify` しない。法務レビュアーが明示的に判断する。
- `declassify` の理由は1〜200文字で、監査に `W-DECLASS` として残す。
- `declassify` できるロールは `legal_reviewer` に限定する。
- レコード全体の `declassify` は禁止されているため、要約・マスクした文字列だけを対象にする。
- `notify(owner)` の sink は `pii` / `internal` だけを受け入れる。`privileged` をそのまま送ると `E-IFLOW-SINK` になる。

### 4.8 registry 案

```json
{
  "name": "contract_review",
  "version": "0.1.0",
  "intent": "契約の法務レビューを起票し、privileged のレビュー本文を法務内に保持し、所有者への共有と監査を制限する",
  "tags": ["contract", "legal", "review", "privileged", "契約", "法務"],
  "slots": {
    "entity": {"type": "entity", "required": true, "desc": "契約エンティティ"},
    "review": {"type": "entity", "required": true, "desc": "契約レビューエンティティ"},
    "reviewer": {"type": "role", "required": true, "desc": "法務レビュアーのロール。* は不可"},
    "owner": {"type": "role", "required": true, "desc": "契約所有者のロール"},
    "on_approved": {"type": "hook", "required": false, "desc": "承認後の処理。業務承認は approval に委ねる"}
  },
  "requires_fields": {
    "status": "String",
    "version": "Int"
  },
  "bound_roles": ["reviewer", "owner"],
  "effects": [
    "read(contracts)",
    "read(reviews)",
    "write(reviews)",
    "notify(legal)",
    "notify(owner)",
    "emit(audit)"
  ],
  "data_policy": {
    "labels": ["pii", "internal", "privileged"],
    "sources": {
      "entity": ["pii", "internal"],
      "review": ["privileged", "pii", "internal"]
    },
    "sinks": {
      "write(reviews)": {"accepts": ["privileged", "pii", "internal"]},
      "notify(legal)": {"accepts": ["privileged", "pii", "internal"]},
      "notify(owner)": {"accepts": ["pii", "internal"]},
      "emit(audit)": {"accepts": ["internal"]}
    },
    "rejects": {
      "net(*)": ["privileged", "pii"]
    }
  },
  "states": ["draft", "in_review", "changes_requested", "approved", "rejected", "superseded"],
  "transitions": [
    {"from": "draft", "on": "submit", "to": "in_review", "effect": "notify(legal)"},
    {"from": "in_review", "on": "request_changes", "to": "changes_requested", "effect": "notify(owner)"},
    {"from": "in_review", "on": "approve", "to": "approved", "effect": "emit(audit)"},
    {"from": "in_review", "on": "reject", "to": "rejected", "effect": "notify(owner)"},
    {"from": "changes_requested", "on": "resubmit", "to": "in_review", "effect": "notify(legal)"},
    {"from": "approved", "on": "supersede", "to": "superseded", "effect": "emit(audit)"}
  ],
  "artifacts": [
    {"path": "api/contracts/reviews/route.ts", "kind": "API", "lines": 90, "desc": "レビューの作成・一覧"},
    {"path": "app/(legal)/contracts/[id]/review.tsx", "kind": "UI", "lines": 100, "desc": "法務レビュー画面"},
    {"path": "app/(owner)/contracts/[id]/status.tsx", "kind": "UI", "lines": 60, "desc": "所有者向け状態表示"},
    {"path": "lib/contract-reviews.ts", "kind": "TS", "lines": 90, "desc": "状態遷移、declassify、監査"},
    {"path": "tests/contract-reviews.test.ts", "kind": "TEST", "lines": 90, "desc": "レビュー・共有・監査のテスト"}
  ],
  "examples": ["examples/contract_review_policy.etsah"],
  "notes": [
    "privileged はアプリが付ける分類ラベルであり、法的な秘匿特権の成立を判定しない。",
    "レビュー本文を所有者へ送るには、legal_reviewer による declassify と理由の記録が必要。",
    "契約の締結・電子署名・業務承認はこのパターンに含めない。"
  ],
  "provenance": {
    "author": "橋元 龍二",
    "date": "2026-12-17",
    "extracted_from": ["contract", "approval"],
    "note": "法務レビューの契約層。法的判断と電子署名は別。"
  }
}
```

### 4.9 利用例（設計スケッチ）

```etsah
# 契約レビュー（情報フロー）: 契約とレビュー本文の PII / privileged は法務内に留め、
# 監査ログには internal だけを流す。所有者への共有は declassify した要約だけ。
app contract_review_flow
  stack nextjs, postgres
  freedom guided

  entity Contract
    id: Id
    title: String @internal
    counterparty: String @internal
    contact_email: String @pii
    value: Money @internal
    start_date: Date @internal
    end_date: Date @internal
    status: String @internal
    version: Int @internal

  entity ContractReview
    id: Id
    contract: Contract
    reviewer: String @pii
    review_body: String @privileged
    comments: String @privileged
    decision: String @internal
    reviewed_at: Date @internal

  policy
    labels pii, internal, privileged
    sink write(reviews) accepts privileged, pii, internal
    sink notify(legal) accepts privileged, pii, internal
    sink notify(contract_owner) accepts pii, internal
    sink emit(audit) accepts internal

  pattern contract_review Contract
    entity: Contract
    review: ContractReview
    reviewer: legal_reviewer
    owner: contract_owner
```

`declassify` を使う共有例は、上記の `share_summary` を別途追加する。設計スケッチの段階では、`declassify` を含めない基本形と、含める共有形を分けてテストする。

### 4.10 保証と未解決

| 種別 | 内容 |
|---|---|
| 保証 | `no privileged to emit(audit)` |
| 保証 | `no pii to emit(audit)` |
| 保証 | `no privileged to notify(contract_owner)` |
| 保証 | `no privileged to net(*)` / `no pii to net(*)`（`net` sink を追加した場合） |
| 未解決 | 条文の法的妥当性、特約条項の網羅性 |
| 未解決 | 電子署名、締結、相手方への送信 |
| 未解決 | 秘密保持特権の成否、権利放棄 |
| 未解決 | 保存期間、リーガルホールド、削除 |
| 未解決 | レビュアーと所有者の同一人物検査（実行時） |

### 4.11 テスト計画

`tests/test_data_policy.py` に追加する。

1. 正例: `contract_review_policy.etsah` をビルドし、`complete: true`、`guarantees` に `no privileged to emit(audit)` と `no privileged to notify(contract_owner)` が入る。
2. fail closed: `emit(audit)` が `privileged` を受け入れるアプリは `E-POLICY` または `E-IFLOW-SINK` で失敗する。
3. fail closed: `notify(owner)` が `privileged` を受け入れるアプリは失敗する。
4. fail closed: `review` スロットを省略したアプリは `E-SLOT` で失敗する。
5. `reviewer: *` は `E-SLOT`。
6. `declassify privileged` を `legal_reviewer` 以外のロールで宣言すると `E-DECLASS` / `E-POLICY`。
7. `declassify` の理由が空、または200文字を超えると `E-DECLASS`。
8. `share_summary` で `declassify` した要約だけが `notify(owner)` に流れる。
9. `security.json` の `declassify` に `privileged` / `share_summary` / `legal_reviewer` が記録される。
10. `security.json` の `sinks["emit(audit)"].accepts` が `["internal"]` だけになる。

### 4.12 実装ファイル

- `patterns/registry/contract_review.json`
- `patterns/examples/contract_review_policy.etsah`
- `patterns/examples/contract_review_share.etsah`（`declassify` の共有例）
- `tests/test_data_policy.py`
- `patterns/PATTERNS.md`
- `CHANGELOG.md`
- `docs/domain-coverage.md`（「未」から「済」へ）
- `patterns/registry/index.json`（`python3 etsahc.py index` で再生成）

## 5. 優先順位と実装順

| 順序 | パターン | 理由 | 依存 |
|---|---|---|---|
| 1 | `expense_claim` | 承認と監査が中心で、`declassify` が不要。既存の `approval` / `crud` に近い | `approval`、`crud`、`auth`（推奨） |
| 2 | `contract_review` | `privileged` と `declassify` の設計が必要。法務ロールと所有者共有の検査が増える | `auth`、`declassify`、`approval`（業務承認） |

`expense_claim` を先に実装し、`data_policy` と `security.json` の型を固めてから、`contract_review` の `privileged` / `declassify` に進む。両方を同時に実装すると、失敗時にどちらのラベル設計が原因か切り分けにくくなる。

## 6. 完了条件

各パターンは次を満たしたとき「済」とする。

1. `patterns/registry/<name>.json` にスロット、効果、状態遷移、`data_policy`、例がある。
2. ラベル付きの `patterns/examples/<name>_policy.etsah` があり、`etsahc build` が `complete: true` を出す。
3. `security.json` に、設計で意図した `guarantees` が入る。
4. `tests/test_data_policy.py` に正例と fail-closed のテストがある。
5. `patterns/PATTERNS.md`、`CHANGELOG.md`、`docs/domain-coverage.md` を更新する。
6. `python3 -m unittest discover -s tests` が成功する。
7. `etsah.py` は変更しない。パターン層だけで完結する。
8. 法的・会計的な判断を言語に埋め込まず、設定値または専門家の確認事項として残す。

## 7. 未決事項

1. `expense_claim` の `max_amount` をパターンのスロットにするか、アプリの `policy` に置くか。現案は「警告用の設定値」としてスロットに置くが、`amount` とのクロスフィールド検査はしない。
2. `contract_review` の `privileged` をアプリ宣言ラベルにするか、Etsah の組み込みラベルにするか。現案はアプリ宣言。組み込みにすると既存アプリのラベル体系と衝突する可能性がある。
3. `contract_review` の `declassify` をパターン側で必須にするか、アプリの共有 flow に任せるか。現案はアプリ側。パターン側で必須にすると、共有しないアプリまで `share_summary` を宣言する必要がある。
4. `net(*)` の拒否を `rejects` に置くか。現案は `contract_review` だけ置く。`expense_claim` は振込を別パターンに分離するため、`net` を持たない。
5. 承認者と申請者の同一人物検査を、`auth.roles` の拡張で契約層に入れるか、実行時統制に残すか。現案は実行時統制。
6. 監査ログのWORM保存・保存期間・リーガルホールドは、`audit` / `archive` / `legal_hold` の将来パターンで扱う。
