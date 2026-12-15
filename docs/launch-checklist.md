# 公開前チェックリスト（オーナー判断）

この文書は、リポジトリを世界向けに出しやすくしたあとに、**オーナーが自分で決めて実行するもの**の一覧です。この Pull Request では、設定変更、リリース、Issue 作成、PyPI への公開、告知の投稿はしていません。

> 更新: 2026-12-06（Asia/Tokyo）。`main` の `24c2d58` を確認しました。この更新は事実確認だけで、GitHub Pages、PyPI、タグ、GitHub Release、Issue、リポジトリ設定は変更していません。

英語 README の先頭は、次の一文です。

> Contracts for AI agents: declare effects and approvals, catch unsafe automations before they run.

現在の `main` には、効果の一致、通信先の許可リスト、事前条件、AST ハッシュ、`agent` / `task` の人間ゲート、整数円の予算、MCP、ブラウザの playground があります。cron の実行、予算の残数、冪等ストアはありません。人材派遣は産業の一例です。告知は、動く検査と、まだ実行しないものとを分けて書いてください。

サンプルや告知に、個人の電話番号・住所・顧客情報・社内情報は入れないでください。作者名が要る箇所は `Ryuji Hashimoto (J-PROUT Inc.)` に揃えています。`LICENSE` の既存の著作権表示は変えていません。

## 1. 英語のリポジトリ説明と topics

現状の説明は、下の提案と同じ英語です。topics は `agents`, `ai`, `code-generation`, `dsl`, `patterns`, `programming-language` です。この確認では変えていません。

提案する説明（About）:

```
Contracts for AI agents: declare effects and approvals, catch unsafe automations before they run.
```

topics は現状を残し、`static-analysis` を足すかどうかを決めてください。`formal-verification` は付けない方がよいです。線形算術の事前条件までで、定理証明器ではありません。

ホームページ欄は空です。GitHub Pages を有効にしたあとで、playground の URL `https://ryujihashimoto.github.io/etsah/playground/` を入れるかどうかを決めてください。

## 2. PyPI への公開

公開していません。`pyproject.toml` の配布名は `prout-lang`、コマンド名は `etsah`、`etsahc`、`etsah-mcp` です。一つマイナー版のあいだ、`prout`、`proutc`、`prout-mcp` も動きます。依存は標準ライブラリだけです。

2026-11-29 に `https://pypi.org/pypi/etsah/json`、`https://pypi.org/pypi/etsah-lang/json`、`https://pypi.org/pypi/prout-lang/json`、`https://pypi.org/pypi/prout/json` を GET し、4つとも 404 でした。公開直前にもう一度確認してください。名前は先に取られることがあります。

公開するなら、オーナーのマシンから `twine` で行ってください。このリポジトリにアップロード用のトークンやワークフローは置いていません。`pyproject.toml` の版は `0.1.0` のままです。既存タグは `v0.6.0` まであるので、PyPI に出す前に版とタグの対応を決めてください。タグを打つ前にアップロードすると、タグと版がずれます。

## 3. GitHub Pages で playground を公開する

Pages は無効のままです。有効にしていません。

公開する場合の入口は `docs/playground/index.html` です。canonical は `https://ryujihashimoto.github.io/etsah/playground/` を指しています。Pages の source を `/docs` にすると、このファイルは同じ URL で公開されます。ホームページ欄に入れる候補もこの URL です。

`demo.html` は `patterns/build/` に生成され、gitignore されています。Pages の入口にはせず、必要なときだけ Actions で `python3 patterns/etsahc.py build patterns/examples/expense.etsah --out patterns/build/expense` を実行し、成果物を別に公開してください。`demo.html` はサーバなしで開く承認デモで、経費精算の例です。人材派遣のビルドは `demo.html` を出しません。

`human-view.html` はリポジトリに含まれていますが、Pages の入口は playground にします。

## 4. Discussions を有効にする

2026-11-29 時点で Discussions は無効です。有効化は設定変更なので、ここでは行っていません。有効にしたあとの入口は `https://github.com/RyujiHashimoto/etsah/discussions` です。質問の既定は、それまで GitHub Issues のままにしています。

## 5. リリースとタグ

2026-11-29 時点で、`v0.1.0` から `v0.6.0` までのタグと GitHub Release が既にあります。`CHANGELOG.md` は Unreleased のままで、既存リリースの名前は PROUT 時代のものです。この PR では新しいタグや GitHub Release を作っていません。

次にリリースを出すときは、`CHANGELOG.md` を更新し、既存タグとの差分を確認したうえで、現在の `main` にタグを打ってください。リリースノートには、次を書いてください。

- 効果と承認の検査が動くこと
- `agent` / `task` の静的検査、整数円の支出上限、外部メール・支払い・契約変更の人間ゲートが `main` にあること
- cron の実行、予算の残数カウンタ、冪等ストアはまだないこと
- パターン層の `data_policy` / `security.json` と情報フローラベルが動くこと
- 生成物は見積もりとデモで、実ソースではないこと

## 6. 連絡先メールと非公開の脆弱性報告

`CONTRIBUTING.md`、`CODE_OF_CONDUCT.md`、`SECURITY.md` に、仮のアドレス `oss@j-prout.co.jp` を書いてあります。**オーナーがこのアドレスを使うと確認するまで、監視されている連絡先ではありません。** 確認しないなら、三つの文書から削除してください。

非公開の脆弱性報告（Settings → Advanced Security → Private vulnerability reporting）は有効にしていません。有効にするまで、`SECURITY.md` の advisory URL は受け付けません。有効にしたあと、公開 Issue に再現手順やペイロードを書かない、という方針のままにしてください。

## 7. 告知の下書き

投稿していません。各コミュニティのルールを確認してから、オーナーが投稿してください。下書きにメールアドレスは入れていません。`agent` / `task` が完成したとは書いていません。

### Show HN

Title:

```
Show HN: Etsah – contracts that catch unsafe AI-agent actions before they run
```

Text:

```
Etsah is a prototype language for putting a checked envelope around an AI agent before it runs.

The agent declares effects (read, write, net, spend, emit). A separate checker rejects a flow whose effects do not match the operations it calls, a network target outside the allow list, or a precondition it can disprove. A passing check prints a canonical AST hash. Humans read a generated summary and a GUI, not only the source.

What you can run today, with Python 3.12 and no dependencies:

  git clone https://github.com/RyujiHashimoto/etsah.git && cd etsah
  python3 etsah.py check examples/refund_fixed.etsah
  python3 patterns/etsahc.py build patterns/examples/expense.etsah --out patterns/build/expense

The third command writes demo.html. Open it and approve or reject. The approved step runs only after approval.

Spend budgets and a human gate before an external email, a payment, or a contract change are static checks on agent/task. The checker does not run cron, store remaining budget, or store idempotency keys. A browser playground lives under docs/playground/ and goes live when GitHub Pages is enabled. MCP is `python3 etsah.py mcp`.

Etsah does not replace Python, Rust, or SQL. impl can be any of them. The contract only records what that code may do. It also does not emit real API or database source yet. Line counts from the pattern compiler are estimates.

A staffing-desk spec is included as one industry example. Statutory numbers are configuration, not built into the language.

MIT. Ryuji Hashimoto (J-PROUT Inc.)
https://github.com/RyujiHashimoto/etsah
```

### r/ProgrammingLanguages

投稿前にサイドバーのルール（自己紹介の頻度、フィードバックの求め方）を確認してください。

Title:

```
Etsah, a prototype contract language: declare an agent's effects and approvals, check them before it runs
```

Text:

```
I have been prototyping a small contract language aimed at AI agents, and I would like feedback on the design rather than on a launch.

The split is: one program writes a spec, a deterministic checker accepts or rejects it, and a human reads a generated summary. The checker is not the model that wrote the spec.

On main today:

- The contract layer checks effect completeness (read, write, net, spend, emit), a network allow list (E-POLICY; the default allowed target is stripe), preconditions in linear arithmetic (false is E-PRE, unproved is a visible runtime guard), and a canonical AST hash.
- The agent/task layer adds integer-yen spend budgets, hourly net/emit limits, and a required human gate before external email, payment, or a contract change.
- The pattern layer is separate. Patterns are JSON manifests. A spec fills slots, and the compiler checks them and estimates an app skeleton. An approval pattern produces a static demo.html where a later step runs only after a person approves. Hook arguments for a notify pattern (channel, recipient versus declared roles) are checked. The pattern layer also checks information-flow labels through `data_policy` and writes `security.json`.

What is not on main: cron execution, an integer-yen remaining-budget counter, and an idempotency store. The pattern compiler still emits reports, demos, and manifests, not real API or database source.

It is deliberately not a superset of existing languages. 1/2, generics syntax, and undefined behavior cannot share one meaning. impl stays in the host language.

Python 3.12, standard library only, MIT:

https://github.com/RyujiHashimoto/etsah

English README, with the Japanese original kept as README.ja.md. SPEC.md (Japanese) is the contract spec; SPEC.en.md is a translation.
```

### Zenn

タイトル:

```
AIエージェントの効果と承認を、実行前に検査する契約言語 Etsah
```

本文:

```
AIに作業を任せるとき、困るのは文章の上手さより、送ってよいメール、引いてよい支払い、変えてよい契約が、実行前に境界として置いてあるかどうかです。Etsah は、その境界を仕様として書き、別の検査器が受け入れる言語の試作です。

分業は三つです。AIが仕様を書く。別のプログラムが検査する。人間は自然言語の要約と GUI を読む。

main で今日動くのは次です。

- 効果（read, write, net, spend, emit）の宣言と、実装との一致
- ネットワーク先の許可リスト
- 線形算術で偽と分かる事前条件はエラー、証明できない条件は実行時ガードとして残す
- 同じ構造なら同じ AST ハッシュ
- パターン層の承認デモ。承認のあとだけ、次の処理が動く

支出の上限と、外部へのメール・支払い・契約変更の人間ゲートは、agent / task の静的検査として入っています。cron は動かさず、予算の残数も冪等ストアもありません。ブラウザの playground は docs/playground/ にあり、GitHub Pages を有効にすると公開されます。MCP は `python3 etsah.py mcp` です。

Python 3.12 と 3.13 で動き、CI の verify もこの二つです。

git clone https://github.com/RyujiHashimoto/etsah.git && cd etsah
python3 etsah.py check examples/refund_fixed.etsah
python3 patterns/etsahc.py build patterns/examples/expense.etsah --out patterns/build/expense

三番目が demo.html を書きます。ブラウザで開いて、承認と差し戻しを押せます。サーバは要りません。

実装言語の置き換えではありません。impl は Python でも Rust でも SQL でもよく、Etsah は「何を読み、何を書き、何を約束するか」だけを持ちます。パターンの build が書くのはレポートとデモとマニフェストで、API や DB の実ソースはまだ出しません。

人材派遣の勤怠・抵触日・請求単価は、産業の一例です。法令の数値は言語に埋め込んでいません。

MIT。仕様の原文は日本語の SPEC.md、英語訳は SPEC.en.md です。
https://github.com/RyujiHashimoto/etsah
```

### Qiita

タイトル:

```
【試作】AIエージェントが実行前に許される効果を宣言する言語 Etsah を3コマンドで動かす
```

本文（投稿時に、コマンド部分だけコードブロックにしてください）:

Etsah は、AIエージェントが実行前にやってよいことを契約として宣言し、別の検査器が危険な自動化を止めるための言語の試作です。

この記事は導入だけです。言語の置き換えではなく、既存の実装の上に契約を載せます。

動かし方。Python 3.12 または 3.13。追加のパッケージはありません。

    git clone https://github.com/RyujiHashimoto/etsah.git && cd etsah
    python3 etsah.py check examples/refund_fixed.etsah
    python3 patterns/etsahc.py build patterns/examples/expense.etsah --out patterns/build/expense

2番目は返金の契約を検査します。効果の過不足と、金額が注文合計を超えるような事前条件を見ます。通ると AST ハッシュを出します。証明できない条件は、黙って通さず警告として残します。

3番目は28行の経費仕様から demo.html を作ります。`patterns/build/expense/demo.html` をブラウザで開くと、申請、承認、差し戻し、却下が押せます。承認のあとだけ、次の処理が動きます。

まだ実行しないもの。支出額や回数は宣言として検査します。残数のカウンタ、cron の実行、冪等ストアはありません。外部メール・支払い・契約変更の人の承認は、agent / task の静的検査です。

読み方。英語 README が入口です。日本語の全文は README.ja.md に残してあります。契約の仕様は SPEC.md（日本語が原文）と SPEC.en.md（訳）です。人材派遣の例は docs/staffing.md にまとめました。言語の中心ではなく、一つの産業例です。

MIT です。https://github.com/RyujiHashimoto/etsah

### X

英語:

```
Etsah is a prototype for AI agents: declare effects and approvals, catch unsafe automations before they run.

Today: effect checks, a network allow list, preconditions, an AST hash, agent/task spend and rate budgets, required human gates for external email, payment, and contract changes, information-flow labels, and an approval demo.

Not yet: cron execution, a remaining-budget counter, and an idempotency store.

MIT, Python stdlib only.
https://github.com/RyujiHashimoto/etsah
```

日本語:

```
Etsah は、AIエージェントが実行前に許される効果と承認を宣言し、危険な自動化を検査で止める言語の試作です。

今日動くのは、効果の一致、通信先の許可リスト、事前条件、ASTハッシュ、agent/task の支出・回数上限、外部メール・支払い・契約変更の人間ゲート、情報フローラベル、承認デモです。

cron の実行、予算の残数カウンタ、冪等ストアはまだありません。

MIT。Python の標準ライブラリだけ。
https://github.com/RyujiHashimoto/etsah
```

## 8. good first issue の候補

Issue は作っていません。オーナーが採用するものだけ開いてください。`etsah.py` の検証器はリファクタリングしない、という既存ルールに従ってください。`patterns/etsahc.py` を変える候補は、変更範囲とテストを Pull Request に明記してください。ラベル `good first issue` と `documentation` がリポジトリにあります。

### 候補 1

Title: `Translate patterns/PATTERNS.md into patterns/PATTERNS.en.md`

Body:

```
Keep patterns/PATTERNS.md as the Japanese original. Add patterns/PATTERNS.en.md as a translation, and link the two at the top.

Do not change the meaning of the Japanese file. If you are unsure of a term, leave the English awkward and note it in the pull request, rather than inventing a feature.

Do not edit etsah.py or patterns/etsahc.py.

Check: the new file covers every heading in PATTERNS.md, and both files link to each other.
```

### 候補 2

Title: `Translate patterns/registry/README.md into README.en.md`

Body:

```
Add patterns/registry/README.en.md. Leave the Japanese README.md in that directory unchanged, apart from a link at the top.

The translation should tell an agent the same discovery steps: read index.json, run etsahc find, open one manifest, build a spec.

Do not edit registry JSON, etsah.py, or patterns/etsahc.py.

Check: a reader who has only the English file can run `python3 etsahc.py find "approval"` from patterns/ and know which manifest fields matter (intent, tags, slots, effects, hooks).
```

### 候補 3

Title: `Translate docs/information-flow.md into docs/information-flow.en.md`

Body:

```
docs/information-flow.md documents the implemented information-flow checks: labels such as pii and secret on fields and values, policy sinks with accepts/rejects, declassify with roles, and implicit flow through if/else. The checker implements these rules.

Add an English translation. Do not change checker behavior, and do not edit etsah.py or patterns/etsahc.py. The Japanese note stays the original.

In the pull request, say that the translation documents the current checker. Link the two files from the English README's documentation table.
```

### 候補 4

Title: `Add examples/hello.etsah with English docs and a unittest`

Body:

```
Add a small contract sample, examples/hello.etsah, with English `doc` strings and fictional names only (no personal contact details, no customer data).

`python3 etsah.py check examples/hello.etsah` should exit 0.

Add a unittest that runs that check. Follow tests/support.py. Do not edit etsah.py or patterns/etsahc.py. Keep the change to the sample, its test, and a link from the docs.

Keep the sample smaller than examples/refund_fixed.etsah. One op, one flow, effects that match.
```

### 候補 5

Title: `Translate docs/diagnostics.md into docs/diagnostics.ja.md`

Body:

```
docs/diagnostics.md already exists and lists the diagnostic codes the checkers emit, with the layer, meaning, and a test or example pointer.

Add docs/diagnostics.ja.md as a Japanese translation. Keep the English page as the original. Every row in the English table should appear in the Japanese table with the same code and layer.

Do not invent codes, do not change checker behavior, and do not edit etsah.py or patterns/etsahc.py. Link the two pages to each other.

Check: a reader can look up E-IFLOW-SINK, E-POLICY, and W-PRE in the Japanese page and find the same meaning and pointer as the English page.
```
