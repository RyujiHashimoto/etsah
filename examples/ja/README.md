# 日本語の業務ルールのテンプレート集

中小企業でよくある判断を、Etsah で書いたサンプルです。各ファイルの冒頭のコメントにも、日本語の説明があります。会社名、人のロール、金額、日付、番号はすべて架空です。人の氏名や連絡先は書いていません。

上限率や金額、承認者は、このサンプルが置いた架空の社内ルールです。法令の数値ではありません。自社で使うときは、各社の規程に合わせて書き換えてください。

| ファイル | 判断 | 使っている仕組み |
|---|---|---|
| [quote_discount_limit.etsah](quote_discount_limit.etsah) | 見積の値引きが上限率（例では 10%）を超えたら止める | 事前条件 `pre` |
| [personal_info_internal_only.etsah](personal_info_internal_only.etsah) | 顧客の個人情報を社外へ出さない。社内の台帳と社内チャットだけで扱う | 情報フローラベルと `sink` |
| [expense_approval.etsah](expense_approval.etsah) | 経費の支払いは、経理担当が承認してから行う | 支払いの `gate`（承認者 `accounting`） |
| [contract_approver.etsah](contract_approver.etsah) | 契約の締結は、代表者が承認してから記録する | 契約変更の `gate`（承認者 `representative`） |
| [rental_return_deadline.etsah](rental_return_deadline.etsah) | 返却日が返却期限より後なら止める。期限当日は通る | 日付の比較を `pre` に書く |

見積の値引き上限は、`discount * 100 <= list_price * max_discount_percent` で見ます。個人情報の例は、`pii` と `confidential` のラベルを付け、外部の通信 `net(*)` がどちらも受け入れないと宣言します。経費と契約の例は、支払いと契約の変更に人の承認ゲートが無いと止まる仕組みを使います。返却期限は、日付どうしの比較です。

`sink` と `policy` の検査は、宣言した flow がどこへデータを渡すかの静的な検査です。`impl native` の中身、つまり顧客台帳（CRM）や社内チャットの実装は、検査器からは信頼されます。同じ宛先の制限は、その実装自身が守る必要があります。検査器は、宣言と違う送り先を実行時に止めません。

見積と返却のサンプルは、flow の中に書いた具体的な数値と日付を、静的に検査します。事前条件が定数の比較で偽だと分かるときは、`etsah check` が `E-PRE` で失敗し、終了コードは 0 ではありません。変数が残っていて真偽を決められない事前条件は `W-PRE` になり、終了コードは 0 のままです。実行時にその条件を守るのは、この flow を呼ぶ側です。

```bash
python3 etsah.py check examples/ja/quote_discount_limit.etsah
python3 etsah.py check examples/ja/personal_info_internal_only.etsah
python3 etsah.py check examples/ja/expense_approval.etsah
python3 etsah.py check examples/ja/contract_approver.etsah
python3 etsah.py check examples/ja/rental_return_deadline.etsah
```

5つとも終了コードは 0 です。
