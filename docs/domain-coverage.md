# 財務・法務のドメイン網羅

Etsah は汎用の業務アプリを生成する言語ではなく、AIエージェントが実行前に守る契約を書く言語である。この文書は、財務・法務・コンプライアンスのどの業務を既存パターンで表現でき、どこがまだ不足しているかを整理する。法令、会計基準、税務の解釈を確定するものではない。実務では、社労士、会計士、税理士、弁護士の確認が必要である。

## 現状

- パターン数: 36
- `data_policy` を持つパターン: 23（`ai_task`, `approval`, `approval_gate`, `assignment`, `auth`, `checkout`, `consent_management`, `contract_review`, `crud`, `data_subject_request`, `dispatch_contract`, `expense_claim`, `invoice_payment`, `journal_entry`, `legal_hold`, `nda`, `notify`, `overtime_agreement`, `refund`, `staffing_billing`, `tax_filing`, `timesheet`, `upload`）
- テスト: `python3 -m unittest discover -s tests`。件数は CI を正とする。
- `security.json` は、ラベル、フロー、sink、declassify、guarantees、unresolved、verified、complete を持つ。

### 状態の記号

| 記号 | 意味 |
|---|---|
| 済 | 専用パターンがあり、`data_policy`、ラベル付き `*_policy.etsah`、テストがある |
| 半 | 既存パターンの組み合わせ、`data_policy` がまだ無い、またはラベル付き `*_policy.etsah` が無い |
| 未 | 専用パターンが無い、または契約層で表現できない |

## 財務

| 業務 | 既存パターン | 状態 | 現在の保証・不足 |
|---|---|---|---|
| 返金 | `refund` | 済 | `no pii to net(stripe)`、`no pii to emit(audit)`。返金上限と権限は契約層 |
| 決済 | `checkout` | 済 | `no pii to net(stripe)`。Webhook と冪等性は未実装 |
| 派遣請求・給与 | `staffing_billing` | 済 | 請求・給与に `pii`/`internal`、監査は `internal` のみ。単価逆転を検査 |
| 勤怠 | `timesheet` | 済 | 承認者・本人への通知に `pii`/`internal`、監査は `internal` のみ |
| 36協定 | `overtime_agreement` | 済 | 承認者通知に `pii`/`internal`、監査は `internal` のみ。法定値は設定値 |
| 経費精算 | `expense_claim` | 済 | `no pii to emit(audit)`。申請・承認・差し戻し・精算依頼を表現。振込、税区分、仕訳、領収書の内容検査は別 |
| 請求書払い | `invoice_payment` | 済 | `no pii to net(bank)`、`no pii to spend(bank)`、`no pii to write(payments)`、`no pii to emit(audit)`、`no pii to net(*)`。請求書の承認、支払予約、銀行送金、失敗・再試行を表現。着金消込、仕訳、税区分、二重支払い防止、承認者と支払実行者の同一人物検査は別 |
| 仕訳・元帳 | `journal_entry` | 済 | `no pii to write(lines)`、`no pii to emit(audit)`、`no pii to net(*)`。仕訳の起票・承認・転記・取消を表現。貸借一致、勘定科目の妥当性、期間締め、試算表・財務諸表は実行時統制または別パターン |
| 税務申告 | `tax_filing` | 済 | `no pii to write(schedules)`、`no pii to emit(audit)`。申告書の作成・承認・税務当局への提出・受理・修正を表現。税額計算、税区分、法令期限、電子署名、支払・還付、保存期間は別。`net(tax_authority)` は納税者識別情報のため `pii` を許可 |
| 予算・予実 | `dashboard` | 半 | 指標の表示のみ。予算残高の実行時カウンタは無い |
| 債権債務・消込 | なし | 未 | 入金消込、未収金、貸倒、相手先照合が未対応 |
| 経費監査・不正検知 | `ai_task` + `approval_gate` | 半 | 効果と承認は検査できる。異常検知モデルと証拠保全は未対応 |

### 財務で先に足すもの

設計案: [expense_claim / contract_review 契約パターン設計案](design/expense-claim-contract-review.md)、[invoice_payment 設計書](design/invoice-payment.md)、[tax_filing 設計書](design/tax-filing.md)

`expense_claim`、`invoice_payment`、`journal_entry`、`tax_filing` は実装済みである。財務の次の候補:

1. `receivable_reconciliation` — 入金消込。未収金、貸倒、相手先照合。
2. `budget` — 予算残高。予算の割当、実行残高、承認済み支出との突合。
3. `tax_payment` — 税額の支払・還付・納付書。`tax_filing` から分離し、支払ネットワークと監査を別契約にする。

## 法務・コンプライアンス

| 業務 | 既存パターン | 状態 | 現在の保証・不足 |
|---|---|---|---|
| 派遣契約 | `dispatch_contract` | 済 | 契約・スタッフ・派遣先の `pii`/`internal` を保存、監査は `internal` のみ。抵触日は仕様定数と実行時検査 |
| 36協定 | `overtime_agreement` | 済 | 上限、警告、硬停止。法定判断ではなく設定値の検査 |
| 承認証跡 | `approval`, `approval_gate` | 半 | 承認なしの外部効果を `E-POLICY` で止める。ラベル付き `approval_policy.etsah` は無い。署名付き承認は `etsah approve` |
| 監査ログ | `emit(audit)` | 半 | `internal` のみを監査に流すパターンが多い。専用パターンとラベル付き例は無く、改ざん防止、保存期間、WORM は未対応 |
| アクセス制御 | `auth` | 半 | ロールと `declassify` の整合。ラベル付き `auth_policy.etsah` は無く、職務分離（SoD）の一般検査は未対応 |
| 契約レビュー | `contract_review` | 済 | `no privileged to emit(audit)`、`no privileged to notify(contract_owner)`。レビュー本文は法務内に保持。電子署名、締結、法的判断は別 |
| NDA | `nda` | 済 | `no confidential to notify(business_owner)`、`no confidential to emit(audit)`、`no confidential to net(*)`、`no pii to emit(audit)`、`no pii to net(*)`。起票・法務レビュー・送付・締結・失効を表現。電子署名、法的効力、開示範囲の実質判断は別 |
| リーガルホールド | `legal_hold` | 済 | `no privileged to write(records)`、`no privileged to notify(records_custodian)`、`no privileged to emit(audit)`、`no pii to emit(audit)`。発行・凍結・解除を表現。削除の実行阻止、WORM保存、復元、法的義務の成立判定は別 |
| 保存期間・削除 | `archive` | 半 | アーカイブの表現のみ。保持期間、削除、法的保留の優先が未対応 |
| 同意管理 | `consent_management` | 済 | `no pii to write(events)`、`no pii to emit(audit)`。同意の依頼・付与・拒否・撤回・期限切れ・更新を表現。法的有効性、自由意思、説明の十分性、撤回後の削除・処理停止、保存期間、WORM は別。`net(consent_portal)` は本人確認のため `pii` を許可 |
| 開示請求（DSAR） | `data_subject_request` | 済 | `no pii to emit(audit)`。受付・本人確認・対応・回答・監査を表現。本人への回答 `net(network)` は `pii` を許可する。本人確認の方法と強度、削除の実行、バックアップ削除、保存期間、法的保留との優先順位、法令期限の判断は別 |
| 電子証拠開示 | なし | 未 | 保全、収集、レビュー、提出、証拠連鎖が未対応 |
| 知的財産・ライセンス | なし | 未 | ライセンス、再利用条件、帰属、輸出管理が未対応 |

### 法務で先に足すもの

設計案: [expense_claim / contract_review 契約パターン設計案](design/expense-claim-contract-review.md)、[consent_management 設計書](design/consent-management.md)

`contract_review`、`nda`、`legal_hold`、`data_subject_request`、`consent_management` は実装済みである。法務の主要パターンは実装済みで、次に足す候補は次の3つ:

1. `e_discovery` — 電子証拠開示。保全、収集、レビュー、提出、証拠連鎖。データソースごとの収集手順は別。
2. `ip_license` — 知的財産・ライセンス。ライセンス条件、再利用範囲、帰属、輸出管理。法的判断は専門家の確認事項とする。
3. `retention_policy` — 保存期間・削除。保持期間、削除証明、法的保留との優先順位。実行時の削除は別。

## その他の業務パターン

財務・法務の周辺で、監査証跡や証拠保全に関係するパターン。

| パターン | 用途 | 状態 | 財務・法務との関係 |
|---|---|---|---|
| `activity_log` | 変更イベントの追記 | 半 | 監査証跡の材料。`data_policy` は未定義 |
| `assignment` | 担当者の割当と変更履歴 | 済 | エンティティへ `pii`/`internal`、監査は `internal` のみ。`assignment_policy.etsah` |
| `checklist` | 確認項目の完了管理 | 半 | コンプライアンス点検。`data_policy` は未定義 |
| `comment_thread` | 案件ごとのコメント | 半 | 申し送り・照会。`data_policy` は未定義 |
| `crud` | 汎用の作成・一覧・更新・削除 | 半 | 経費・契約の台帳に使う。専用のラベル付き例は無い |
| `csv_export` | CSV 書き出し | 半 | 外部持ち出しの統制が未定義。読み取りのみで sink が無い |
| `due_date` | 期限の表示 | 半 | 法務・財務の期限管理。`data_policy` は未定義 |
| `labels` | 分類ラベルの付与 | 半 | 秘匿・保存区分の材料。`data_policy` は未定義 |
| `matching` | スタッフと案件の候補照合 | 半 | 派遣の需給。`write(matches)` の `data_policy` は未定義 |
| `notify` | メールや Slack への通知 | 半 | `net(channel)` の sink はある。テンプレート本文は source に入っておらず、ラベル付き例は無い |
| `scene` | 分岐教材・ゲームブック | 半 | 研修用。財務・法務の統制対象外 |
| `search` | 横断検索 | 半 | 検索結果の権限漏れが課題。`data_policy` は未定義 |
| `survey` | 評価・アンケート | 半 | 顧客の声。`write(responses)` の `data_policy` は未定義 |
| `upload` | 署名付き URL でのファイル保存 | 済 | `pii`/`internal` を storage へ送る。`secret` を拒む保証は、アプリが `secret` を受け付けないときの静的報告。`upload_policy.etsah` |
| `work_queue` | 未処理案件の一覧 | 半 | 法務・経理の滞留管理。`data_policy` は未定義 |

## 横断統制

財務・法務で共通して必要な統制は、パターン単体ではなく契約層と組み合わせて検査する。

| 統制 | 現在 | 次に必要 |
|---|---|---|
| 人間の承認ゲート | `approval_gate` と `agent`/`task` の `E-POLICY` | 承認者の職務分離、代理承認、承認期限 |
| 監査証跡 | `emit(audit)` と `audit: ast_hash` | 追記専用ストア、ハッシュ連鎖、保存期間、WORM |
| 情報フロー | `@pii`、`@secret`、`sink accepts/rejects`、`declassify` | 目的制限、同意との連携、保持期間後の削除 |
| 職務分離 | `auth.roles` と `declassify` のロール整合 | 申請者と承認者の同一人物禁止、支払実行と承認の分離 |
| 金額の完全性 | `Money`、`Rate`、`spend` の上限 | 二重支払い防止、冪等キー、消込、端数処理 |
| 法令・会計基準 | 法定値は設定値として受け取る | 専門家レビュー、版管理、根拠条文の記録 |
| 保存・削除 | `archive` の表現 | 保存期間、リーガルホールド、削除証明、復元 |

## 完了条件

ある業務を「網羅した」と言うには、次を満たす。

1. `patterns/registry/<name>.json` にスロット、効果、成果物、`data_policy` がある。
2. ラベル付きの `patterns/examples/<name>_policy.etsah` があり、`etsahc build` が `complete: true` を出す。
3. `security.json` に、その業務で守るべき `guarantees` が入る。
4. `tests/test_data_policy.py` に正例と fail-closed のテストがある。
5. 法定値・会計基準・税務判断を言語に埋め込まず、設定値または専門家の確認事項として扱う。
6. 実行時統制（承認、予算、冪等性、監査ストア）は、契約層の検査と区別して説明する。

## 注意

この文書は実装の現在地を示すもので、法的助言ではない。財務・法務の実務に使う前に、対象国の法令、会計基準、税務、労働法、個人情報保護法、契約法について、有資格の専門家の確認が必要である。
