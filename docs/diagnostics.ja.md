# 診断コード

[English](diagnostics.md)

このページでは、現行のチェッカーが出力する診断コードを説明します。記述が [SPEC.md](../SPEC.md) と異なる場合は、SPEC.md を優先します。

契約チェッカーは `etsah.py`、パターンチェッカーは `patterns/etsahc.py` です。`E-DUP`、`E-TYPE`、`E-POLICY` は両方が出力するため、それぞれ一つの行にまとめています。

| コード | 対象 | 意味 |
|---|---|---|
| `E-PARSE` | 契約 | ソースに構文エラーがあります。チェッカーは最初の構文エラーで停止します（`tests/test_checker.py`）。 |
| `E-LABEL` | 契約 | ラベル名が予約済み、重複、不正、またはラベル注釈を付けられない位置に書かれています（`tests/test_information_flow.py`）。 |
| `E-DUP` | 両方 | 同じ名前または効果が二重に宣言されています。 |
| `E-TYPE` | 両方 | 型、演算子、引数、フィールド、戻り値のいずれかが宣言と一致しません（`examples/refund_broken.etsah`）。 |
| `E-UNDEF` | 契約 | 変数、操作、エージェントのいずれかが未宣言のまま使われています（`tests/test_checker.py`）。 |
| `E-FIELD` | 契約 | 指定された名前のフィールドが型にありません（`tests/test_checker.py`）。 |
| `E-ARITY` | 契約 | 呼び出し時の引数の数が操作の宣言と一致しません（`tests/test_checker.py`）。 |
| `E-DECLASS` | 契約 | `declassify` の引数が足りない、その場所でポリシーが許可しないラベルを指定している、レコード全体に適用している、または `pre` や `post` の中で使用しています（`tests/test_information_flow.py`）。 |
| `W-DECLASS` | 契約 | 許可された `declassify` が、人による確認のために記録されています（`examples/information_flow_safe.etsah`）。 |
| `E-EFF` | 契約 | 宣言した効果が本体の実行する効果と一致しないか、効果の種別が不明です（`examples/refund_broken.etsah`）。 |
| `E-FLOW` | 契約 | フローまたはタスクの末尾に return がないか、return の後に文があります。 |
| `E-PRE` | 契約 | チェッカーが評価できた呼び出し箇所で事前条件が偽です（`examples/refund_broken.etsah`）。 |
| `W-PRE` | 契約 | チェッカーが事前条件を証明できなかったため、その呼び出しには実行時の検査が必要です（`tests/test_checker.py`）。 |
| `E-IFLOW-CONTRACT` | 契約 | 事前条件または事後条件がラベル付きの値を読み取っています（`tests/test_information_flow.py`）。 |
| `E-IFLOW-RET` | 契約 | 戻り値に、宣言された戻り値の型にはないラベルが付いています（`tests/test_information_flow.py`）。 |
| `E-IFLOW-ARG` | 契約 | 引数に、仮引数が受け入れないラベルが付いています（`examples/prompt_injection_leak.etsah`）。 |
| `E-IFLOW-SINK` | 契約 | ラベル付きの値が、そのラベルを拒否する、または受け入れるよう宣言されていないシンクに到達します（`tests/test_information_flow.py`）。 |
| `E-SINK` | 契約 | `sends` 句がネイティブ操作以外に付いているか、未知の仮引数、`read`、または操作で宣言していない効果を指定しています（`tests/test_information_flow.py`）。 |
| `E-SINK-UNBOUND` | 契約 | ネイティブ操作がラベル付きデータを転送しますが、どの引数がどの効果に渡るか指定されていません（`tests/test_information_flow.py`）。 |
| `E-POLICY` | 両方 | 契約の許可リスト、ゲート、ネットワークホスト、予算、またはレート制限に違反しています。パターンのマニフェストポリシーに違反している場合や、パターンの `data_policy` がアプリのポリシーで許可されていないラベルを要求している場合も該当します（`patterns/examples/data_policy_leak.etsah`）。ほかに、宣言済みの `auth.roles` に `declassify` のロールが含まれない、`data_policy` に未知のキーがある、`sources` が存在しないエンティティのフィールドを指す、読み取り以外の効果に具体的な `sinks` ルールがない、といった場合に出力されます。該当する効果を網羅するには具体的なシンクが必要で、`rejects` だけのルールやワイルドカードのシンクでは不足します。ワイルドカードは `rejects` に指定します。`automation.effects_slot` による動的な `net` または `spend` 効果も、パターン層で具体的な対象を特定できないため拒否されます。`read(...)` はソースとして扱われ、`sink` ルールに書くと拒否されます。 |
| `W-BUDGET` | 契約 | タスクが支出を行いますが、`limit spend` でその支出額が小数として指定されていません（`tests/test_ledger.py`）。 |
| `E-ENTITY` | パターン | エンティティにフィールドがないか、パターンが必要とするフィールドがありません。 |
| `E-TARGET` | パターン | パターンにエンティティの指定がないか、対象のエンティティまたはスロットが未宣言です。 |
| `E-SLOT` | パターン | 必須のスロットがないか、値をパターンが受け入れません。 |
| `W-POLICY` | パターン | パターンポリシーの警告です。免除用スロットが設定され、メッセージが法的見解に当たらない場合や、ラベル付きアプリが実装を信頼するカスタムブロックを含む場合に出力されます。 |
| `E-HOOK` | パターン | フックの対象が見つからない、対象が曖昧、または対象のパターンが適用されていません。 |
| `E-STACK` | パターン | 仕様にスタックの対象が宣言されていません。 |
| `E-FREEDOM` | パターン | `freedom` が `strict`、`guided`、`open` のいずれでもないか、strict モードにカスタムブロックがあります。 |
| `E-PATTERN` | パターン | パターン名がレジストリに登録されていません。 |
| `W-SLOT` | パターン | パターンで定義されていない名前のスロットを検出し、チェッカーが無視しました。 |
| `E-CONFLICT` | パターン | 一度しか適用できないパターンが二回適用されています。 |
| `E-CUSTOM` | パターン | カスタムブロックに正の `lines` 見積もりがないか、guided モードで `why` がありません。 |
| `E-SCENE` | パターン | シーンに一意の ID がないか、選択肢が未宣言のシーンを指しています。 |
| `E-HOOK-ARG` | パターン | フックの引数が対象スロット、または `auth` で宣言されたロールと一致しません。 |
