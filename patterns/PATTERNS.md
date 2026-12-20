# Etsah Patterns v0.2 — AIが速く書くためのパターン言語

## 前提：人間が欲しがる形は有限

Webアプリの依頼は、驚くほど同じ形の組み合わせでできている。認証、一覧、詳細、作成、編集、削除、検索、ページネーション、決済、返金、通知、ダッシュボード、ファイルアップロード。AIから見れば、これは有限のパターン集合と、その合成問題である。

長尾は確かにある。しかし長尾に時間を使う前に、頭の部分を一瞬で生成できる言語が必要になる。Etsah Patternsは、その「頭」を言語の第一級要素にしたものである。

## 設計：パターンを第一級にする

プログラムは「パターンの適用」の列である。AIはコードを書かない。エンティティを宣言し、パターンにスロットを埋める。コンパイラがデータベース、API、UI、テストを決定論的に展開する。

```
app shop
  stack nextjs, postgres, stripe
  freedom guided

  entity Order
    id: Id
    total: Money
    status: OrderStatus

  pattern crud Orders
    entity: Order
    access: admin
    search: [id, status]
    paginate: 20

  pattern refund
    entity: Order
    payment: stripe
    policy: admin_only
```

## 三つの速度

1. **書く速度** — 1行のパターンが数百行を生む。ボイラープレートを生成しない。
2. **検証する速度** — パターンのスロットは型付き。足りないスロット、存在しないエンティティ、権限の矛盾をコンパイル時に検出する。
3. **直す速度** — 生成物はパターンとスロットから決まる。修正は仕様の1行を変える。生成物を手で直さない。

## 自由度ダイヤル

- `strict` — パターンのみ。最も速く、最も検証しやすい。新規事業の立ち上げ向け。
- `guided` — パターン + `custom` ブロック。customには `why` が必須。既存業務ロジックとの接続向け。
- `open` — パターン + 任意のコード。最も自由だが、検証はEtsahの契約層に委ねる。

自由度は言語の外にあるのではなく、言語のモードとして明示する。これにより「速いが縛られる」と「自由だが遅い」のトレードオフを、プロジェクトごとに選べる。

## パターンライブラリ

| パターン | 生成物 | 必須スロット |
|---|---|---|
| `auth` | ユーザー、セッション、サインイン、ルート保護 | provider |
| `crud` | テーブル、一覧/詳細API、管理画面、バリデーション、テスト | entity |
| `checkout` | 決済セッション、Webhook、チェックアウト画面 | entity, payment |
| `refund` | 返金API、返金ボタン、監査ログ、テスト | entity, payment |
| `dashboard` | 指標API、集計、ダッシュボード画面 | entity, metrics |
| `search` | 検索API、フィルタUI、インデックス | entity, fields |
| `notify` | メール/Slack通知、テンプレート | channel |
| `upload` | 署名付きURL、アップロードUI、ウイルススキャン | entity, field |
| `approval` | 承認テーブル、申請/承認API、承認画面、状態遷移、テスト | entity, approver |
| `expense_claim` | 経費の申請、承認、差し戻し、精算依頼、監査 | entity, applicant, approver |
| `contract_review` | 契約の法務レビュー、承認、差し戻し、監査 | entity, review, reviewer, owner |
| `invoice_payment` | 請求書の承認、支払予約、銀行送金、失敗・再試行、監査 | entity, payment, requester, approver, payer, network |
| `journal_entry` | 仕訳の起票、承認、転記、取消、監査 | entity, line, account, requester, approver, period |
| `tax_filing` | 税務申告書の作成、承認、税務当局への提出、受理、修正、監査 | entity, schedule, authority, preparer, approver, tax_type, period, network |
| `nda` | NDAの起票、法務レビュー、送付、締結、失効、監査 | entity, counterparty, owner, approver, term_months, disclosure_scope |
| `legal_hold` | リーガルホールドの発行、対象レコードの凍結、解除、監査 | entity, record, custodian, approver, matter |
| `data_subject_request` | 開示・削除・訂正請求の受付、本人確認、対応、回答、監査 | entity, subject, subject_role, handler, approver, request_type, network |
| `consent_management` | 同意の依頼、付与、拒否、撤回、期限切れ、更新、監査 | entity, subject, subject_role, owner, purpose, event, network |
| `scene` | 選択肢で移動するHTMLの場面 | title, body |
| `activity_log` | 時系列イベントの追記・表示、テスト | entity, events |
| `archive` | アーカイブ状態、一覧からの除外、復元 | entity, timestamp |
| `assignment` | 担当者の割り当て、変更履歴 | entity, assignee |
| `checklist` | 確認項目、完了状態、テンプレート | entity, template |
| `comment_thread` | コメントの追加、時系列表示 | entity, author |
| `csv_export` | 列を指定したCSV出力 | entity, columns |
| `due_date` | 期限の表示、期限超過の判定 | entity, deadline |
| `labels` | 複数ラベルの付け外し、絞り込み | entity, vocabulary |
| `survey` | 対応後の評価記録、集計 | entity, scale |
| `work_queue` | 優先度順の作業一覧 | entity, priority |
| `timesheet` | 勤怠の提出、派遣先承認、時間外上限のスロット | entity, approver |
| `overtime_agreement` | 36協定の上限、警告（notify）と硬停止（reject）。一般則を既定かつ天井にする | entity, timesheet, warn_at_hours, on_warning, on_limit |
| `dispatch_contract` | 個別契約、就業条件、通知された抵触日と、開始日から計算した抵触日 | entity, staff, client, start_date, end_date, conflict_date |
| `staffing_billing` | 請求と給与、請求単価 >= 支払単価、勤怠承認の必須 | entity, timesheet, bill_rate, pay_rate |
| `matching` | スタッフと案件をスキル欄で結ぶ候補一覧 | staff, opening, skills |
| `ai_task` | AIの定期実行・行追加・webhook。効果、予算、回数、再試行、冪等キー、監査 | entity, trigger, steps, effects, audience, spend_per_run, spend_per_period, period, net_per_hour, emit_per_hour, retries, escalate_to, idempotency_key, audit |
| `approval_gate` | 社外への送信、支払い、契約変更の前の人の承認 | entity, approver, action, audience |
`Date`（`YYYY-MM-DD`）、`Duration`（`7.5` または `7h30m`）、`Rate`（非負の十進数、円の時間単価）はパターン層のフィールド型とスロット型である。マニフェストの `constraints` がスロットの値を比較し、`field_types` がエンティティの型を見る。`requires_patterns` は、請求のように他のパターン（勤怠承認）が同じ仕様に無いとエラーにする。36協定の上限はスロットで、一般則の天井を超える値だけをエラーにする。抵触日は通知日に加え、仕様の派遣期間から計算する。どちらも実績データは見ない。人材派遣での使い方と、社労士の確認が要る箇所は `docs/staffing.md` に書いた。

`ai_task` の `automation` は、トリガーに対応するスロット、効果と予算の一致、社外への `emit` / `net` と `spend` と契約変更に `approval_gate` が要ることを仕様時に検査する。`count` は非負整数、`cron` は5欄の数値 cron である。使い方と、契約層へまだ移していない構文は `docs/ai_automation.md` に書いた。

パターンは `registry/<name>.json` のマニフェストとして定義する。`etsahc.py index` が `registry/index.json` を作り、`etsahc.py find` が `intent` と `tags` から候補を返す。AIはコードを読まずに、この索引とマニフェストだけでパターンを発見・適用できる。

## 情報フロー

エンティティのフィールドに `@pii` のようなラベルを付けると、パターンコンパイラは「どのラベルが、どのパターンの、どの sink に流れるか」を仕様時に検査する。アプリ側は `policy` ブロックで許可と拒否を宣言する。

```text
app expense_flow
  stack nextjs, postgres
  entity Expense
    id: Id
    amount: Money @internal
    note: String @pii
  policy
    labels pii, internal, secret
    sink write(Expense) accepts pii, internal
    sink write(approvals) accepts pii, internal
    sink notify(manager) accepts pii, internal
    sink emit(audit) accepts internal
    sink net(*) rejects secret
  pattern approval Expense
    entity: Expense
    approver: manager
```

パターンのマニフェストは `data_policy` で、読み込み元、要求する sink と許可ラベル、拒否ラベル、declassify を宣言する。アプリの `policy` とマージし、パターンが要求するラベルをアプリが許可していなければ `E-POLICY` で止まる。ラベル付きデータに `data_policy` のないパターンを適用した場合も `E-POLICY` になる（fail closed）。

`data_policy` を持つパターンは、`effects` に列挙した非 read の effect を、具体的な target を持つ `sinks` ルールで覆う必要がある。`rejects` だけでは coverage にならず、`net(*)` のようなワイルドカード sink も使えない（ワイルドカードは `rejects` にだけ書ける）。たとえば `write(approvals)` を実行するパターンが `write(...)` のルールを宣言していなければ、マニフェスト検証エラーになる。`read(...)` は入口であり sink ではないため、`sinks`/`rejects` には書けない。`sinks` の各ルールは `accepts` を必須にし、空リストを許可する。`rejects` は非空リストを必須にする。未知のトップレベルキー、`sinks` ルール内の未知キー、`declassify` の未知キーも拒否する。これにより、空の `data_policy` や綴り間違いが「検証済み」と誤って主張されるのを防ぐ。

`auth` が `roles` を宣言しているときは、アプリの `policy` とパターンの `data_policy` にある `declassify` のロールがその集合に含まれるかも検査し、含まれなければ `E-POLICY` にする。custom ブロックは実装を信頼するため、`W-POLICY` の警告と `security.json` の `unresolved` に残る。

`build` は `security.json` を出力する。`labels`、パターンごとの `flows`（運ぶラベルを含む）、マージ後の `sinks`、`declassify`、検査に成功した `guarantees`、検査できていない `unresolved`、エラーの有無を示す `verified` と、検証が完了したかどうかを示す `complete` を読める。`sinks` はアプリの宣言そのものではなく、アプリ側の exact/wildcard を解決し、パターンが実際に使う sink についてはパターンの要求とアプリの許可の交差を記録する。`guarantees` は各フローが実際に運ぶラベルと、そのフローが使う sink の組だけを対象にし、アプリが受け入れるラベルを「流れない」と誤って保証しない。`automation.effects_slot` を持つ `ai_task` では、動的な `write` を flow に含め、読み取り専用の利用には write sink を要求しない。動的な `net`/`spend` は具体 target がないため、ラベル付きアプリでは `E-POLICY` で fail closed になる。`report.html` にもラベル、sink、declassify、未解決件数と、検証済みだが未解決がある場合の表示をする。

```bash
python3 etsahc.py build examples/data_policy.etsah --out build/data_policy
cat build/data_policy/security.json
```

`examples/data_policy.etsah` は安全な例、`examples/data_policy_leak.etsah` は承認者への通知で `pii` を許可していない漏洩例で、後者は `E-POLICY` で終了コード 1 を返す。

`refund` と `checkout` も `data_policy` を持つ。注文の `pii` と `internal` は `write(payments)` または `write(orders)` に保存できるが、`net(payment)` は `internal` だけを受け付ける。`refund` の `emit(audit)` も `internal` だけである。`examples/refund_policy.etsah` をビルドすると `no pii to net(stripe)` と `no pii to emit(audit)`、`examples/checkout_policy.etsah` をビルドすると `no pii to net(stripe)` が `security.json` の `guarantees` に入る。

`expense_claim` も `data_policy` を持つ。申請者と領収書の `pii`、金額などの `internal` は `write(expenses)`、承認者への `notify(approver)`、申請者への `notify(applicant)` に流せるが、`emit(audit)` は `internal` だけを受け付ける。`examples/expense_claim_policy.etsah` をビルドすると `no pii to emit(audit)` が `security.json` の `guarantees` に入る。振込、会計仕訳、税区分、領収書の実在検査はこのパターンに含めない。

`contract_review` も `data_policy` を持つ。契約の `pii`/`internal` とレビュー本文の `privileged` は `write(reviews)` と `notify(legal)` に流せるが、所有者への `notify(owner)` は `pii`/`internal` だけ、`emit(audit)` は `internal` だけを受け付ける。`net(*)` は `privileged` と `pii` を拒否する。`examples/contract_review_policy.etsah` をビルドすると `no privileged to emit(audit)`、`no privileged to notify(contract_owner)`、`no privileged to net(*)` が `security.json` の `guarantees` に入る。`privileged` はアプリが付ける分類ラベルであり、法的な秘匿特権の成立を判定しない。

`invoice_payment` も `data_policy` を持つ。請求書の `pii`/`internal` は `write(invoices)` と、承認者・起票者への通知に流せるが、`write(payments)`、`net(network)`、`spend(network)`、`emit(audit)` は `internal` だけを受け付ける。`net(*)` は `pii` を拒否する。`examples/invoice_payment_policy.etsah` をビルドすると `no pii to net(bank)`、`no pii to spend(bank)`、`no pii to write(payments)`、`no pii to emit(audit)`、`no pii to net(*)` が `security.json` の `guarantees` に入る。銀行振込の実行、着金消込、会計仕訳、税区分、承認者と支払実行者の同一人物検査はこのパターンに含めない。

`journal_entry` も `data_policy` を持つ。仕訳ヘッダーの `pii`/`internal` は `write(journals)` と承認者・起票者への通知に流せるが、明細の `write(lines)` と `emit(audit)` は `internal` だけを受け付ける。`net(*)` は `pii` を拒否する。`examples/journal_entry_policy.etsah` をビルドすると `no pii to write(lines)`、`no pii to emit(audit)`、`no pii to net(*)` が `security.json` の `guarantees` に入る。貸借一致、勘定科目の妥当性、期間締め、試算表・財務諸表の生成はこのパターンに含めない。

`tax_filing` も `data_policy` を持つ。申告書の `pii`/`internal` は `write(filings)`、税務当局への提出 `net(network)`、作成者・承認者への通知に流せるが、申告内訳の `write(schedules)` と `emit(audit)` は `internal` だけを受け付ける。`examples/tax_filing_policy.etsah` をビルドすると `no pii to write(schedules)`、`no pii to emit(audit)` が `security.json` の `guarantees` に入る。税務当局への提出には納税者識別情報が必要なため、`no pii to net(*)` は主張しない。税額計算、税区分の妥当性、法令上の期限、電子署名、支払・還付はこのパターンに含めない。

`nda` も `data_policy` を持つ。NDA本文の `confidential` と連絡先の `pii` は `write(ndas)`、法務レビュアー、相手方への通知に流せるが、事業オーナーへの `notify(owner)` は `pii`/`internal` だけ、`emit(audit)` は `internal` だけを受け付ける。`net(*)` は `confidential` と `pii` を拒否する。`examples/nda_policy.etsah` をビルドすると `no confidential to notify(business_owner)`、`no confidential to emit(audit)`、`no confidential to net(*)`、`no pii to emit(audit)`、`no pii to net(*)` が `security.json` の `guarantees` に入る。電子署名、契約締結の法的効力、開示範囲の実質的な妥当性はこのパターンに含めない。

`legal_hold` も `data_policy` を持つ。案件メモの `privileged` と対象レコードの `pii` は `write(holds)` と法務レビュアーへの通知に流せるが、カストディアンへの `notify(custodian)` は `pii`/`internal` だけ、`emit(audit)` は `internal` だけを受け付ける。`net(*)` は `privileged` と `pii` を拒否する。`examples/legal_hold_policy.etsah` をビルドすると `no privileged to write(records)`、`no privileged to notify(records_custodian)`、`no privileged to emit(audit)`、`no privileged to net(*)`、`no pii to emit(audit)`、`no pii to net(*)` が `security.json` の `guarantees` に入る。削除の実行阻止、WORM保存、復元、法的な保全義務の成立判定はこのパターンに含めない。

`data_subject_request` も `data_policy` を持つ。請求者エンティティと対象者エンティティの `pii` は、`write(requests)`、本人への回答チャネル `net(network)`、担当者・承認者・本人への通知に流せる。監査 `emit(audit)` だけは `internal` に制限する。`examples/data_subject_request_policy.etsah` をビルドすると `no pii to emit(audit)` が `security.json` の `guarantees` に入る。本人への回答は `pii` を運ぶ必要があるため、`no pii to net(*)` は主張しない。本人確認の方法と強度、削除の実行、バックアップからの削除、保存期間、法的保留との優先順位、法令上の期限の判断はこのパターンに含めない。

`consent_management` も `data_policy` を持つ。本人情報と同意証跡の `pii` は、`write(consents)`、本人への確認チャネル `net(network)`、本人・責任者への通知に流せるが、同意イベントの `write(events)` と `emit(audit)` は `internal` だけを受け付ける。`examples/consent_management_policy.etsah` をビルドすると `no pii to write(events)`、`no pii to emit(audit)` が `security.json` の `guarantees` に入る。本人への確認は `pii` を運ぶ必要があるため、`no pii to net(*)` は主張しない。同意の法的有効性、自由意思、説明の十分性、撤回後の削除・処理停止、保存期間、WORM はこのパターンに含めない。

`timesheet` も `data_policy` を持つ。スタッフの `pii` と勤怠の `internal` は `write(timesheets)`、承認者への `notify(client_manager)`、本人への `notify(staff)` に流せるが、`emit(audit)` は `internal` だけを受け付ける。`examples/timesheet_policy.etsah` をビルドすると `no pii to emit(audit)` が `security.json` の `guarantees` に入る。

`staffing_billing` も `data_policy` を持つ。請求書と勤怠の `pii` と `internal` は `write(invoices)` と `write(payroll)` に保存できるが、`emit(audit)` は `internal` だけを受け付ける。`examples/staffing_billing_policy.etsah` をビルドすると `no pii to emit(audit)` が `security.json` の `guarantees` に入る。

`assignment` も `data_policy` を持つ。案件の `pii` と `internal` は `write(Ticket)` に保存できるが、`emit(audit)` は `internal` だけを受け付ける。`examples/assignment_policy.etsah` をビルドすると `no pii to emit(audit)` が `security.json` の `guarantees` に入る。

`upload` も `data_policy` を持つ。これは宣言したラベルと、パターンがモデルした flow についてのビルド時の静的な検査であり、アップロードされたファイルの中身は見ない。書類の `pii` と `internal` は `write(storage)` と `net(storage)` の sink ルールで受け付け、`secret` はパターン側で `net(storage)` の拒否として宣言する。アプリの `policy` がその sink で `secret` を許可していないとき、`examples/upload_policy.etsah` の `security.json` に `no secret to net(storage)` が入る。アプリが `secret` を明示的に許可した場合、その保証は出さない。

`dispatch_contract` も `data_policy` を持つ。契約、スタッフ、派遣先の `pii` と `internal` は `write(contracts)` に保存できるが、`emit(audit)` は `internal` だけを受け付ける。`examples/dispatch_contract_policy.etsah` をビルドすると `no pii to emit(audit)` が `security.json` の `guarantees` に入る。

`overtime_agreement` も `data_policy` を持つ。これはビルド時の `security.json` が、宣言したラベルとモデルした flow を報告するものであり、通知や監査ログを実行時に濾過する処理ではない。勤怠と協定エンティティの `pii` と `internal` は `notify(approver)` の sink ルールで受け付け、`emit(audit)` は `internal` だけを受け付ける。`examples/overtime_agreement_policy.etsah` をビルドすると `no pii to emit(audit)` が `security.json` の `guarantees` に入る。

## 展開の例

`crud Orders` は次を生成する。

```
db/schema.sql#orders
api/orders/route.ts
api/orders/[id]/route.ts
app/(admin)/orders/page.tsx
app/(admin)/orders/[id]/page.tsx
lib/validation/order.ts
lib/permissions.ts
tests/orders.test.ts
```

合計は約430行。仕様は7行。これが「高速に開発できる」の中身である。

## 人間向けデモ

`build` は `report.html` に加えて `demo.html` を生成する。承認パターンを含む仕様なら、申請→承認→差し戻しをブラウザで操作でき、承認後にだけ `on_approved` の処理が動くことを確認できる。サーバも外部依存も不要で、生成されたHTMLを開くだけでよい。

```bash
python3 etsahc.py build examples/expense.etsah --out build/expense
open build/expense/demo.html
```

デモは仕様の `entity`、`approver`、`on_approved` から決定論的に生成される。人間はパターン名とスロットを確認し、ボタンを押して状態遷移を見る。コードを読む必要はない。

## 状態遷移をデータで持つ

`approval` のマニフェストは `states` と `transitions` を持つ。`draft` から `pending`、`approved`、`returned`、`rejected` への遷移がデータとして定義され、`validate()` は遷移元・遷移先が `states` に含まれることを検査する。

`on_approved` は custom ブロックか、適用済みの別パターンを参照しなければならない。存在しない名前を書くと `E-HOOK` で止まる。この検査は `on_approved` だけでなく、`checkout.success` など `type: hook` のスロットすべてに適用される。パターンが持たないスロットを書いた場合は `W-SLOT` 警告を出し、黙って無視しない。

`approval` のフックは `notify` を想定しており、`channel` と `recipient` を引数として要求する。`notify` の `channel` が `email` / `slack` 以外なら `E-HOOK-ARG`、`recipient` が `auth.roles` に含まれなければ `E-HOOK-ARG` になる。`notify` を適用していない場合や、複数回適用して参照先が曖昧な場合も `E-HOOK` で止まる。

## なぜ「最も自由度が高い」と言えるのか

- パターンは追加できる。ユーザーもAIも、新しいパターンをライブラリに足せる。
- `custom` ブロックで任意のコードを埋め込める。Etsahの契約で効果と事前条件を宣言する。
- ターゲットは一つではない。Next.js、Rails、Django、Phoenixなど、同じ仕様から複数のスタックに展開できる。
- 生成物は決定論的で、差分が安定する。AIが何度生成しても同じ結果になる。

## 限界

- パターンに当てはまらないプロダクトは、`open` モードでも遅くなる。長尾は消えない。
- パターンの組み合わせ爆発は、テストの組み合わせ爆発になる。合成の検証が必要。
- 生成物の品質はパターンライブラリの品質に依存する。ライブラリは言語の一部である。
- `on_approved` が custom ブロックを指す場合、その引数スキーマまではまだ検証できない。標準パターンを指すフックの引数は検証できる。

## Etsahとの関係

Etsahは「何を保証するか」を書く契約言語。Etsah Patternsは「何を作るか」を書くパターン言語。パターンは契約を運び、`custom` ブロックはEtsahで検証される。二つは置き換えではなく、上下の層である。
