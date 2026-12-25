# 設計 #5 まるばつゲームを作る

書く者：jissou　もと：要件 `docs/requirements/5-tic-tac-toe.md`（#15 まで）、相談 #11、サイトの指定への人間の答え [#13](https://github.com/hirahiratriangle/marubatsu/issues/13)

A1 などの番号は要件のものです。使う人に見える振る舞いは、要件を正とします。「試作で見た」は、使い捨ての試作（リポジトリには入れていません）を、この起動の環境で動かした結果です。指定のないものは Chrome 159 と Node 24、WebKit 27.2・Firefox 162 は Playwright の Linux 版です。アプリの実装の確かめではありません。

## 1. ファイル

| ファイル | 中身 |
|---|---|
| `app/index.html` | 枠だけ。文字コード、CSP の meta、viewport、`<link rel="icon" href="data:,">`、題、CSS と JS の読み込み、空の `<main id="game">`。反復 2 で、読み込めなかったときの文（A23） |
| `app/style.css` | 見た目のすべて |
| `app/rules.js` | 判定とコンピューターの手。画面・時刻・乱数に触れない |
| `app/main.js` | 場面、操作、画面の書き換え |

- JS は、`<body>` の `<main id="game">` のすぐあとに、`<script src="rules.js">`、`<script src="main.js">` の順で書く（`defer`・`async` は付けない。理由は 8）。`type="module"` は枠の中で読めないので使わない。道はすべて、頭に `/` を付けない相対で書く
- `rules.js` は `const Rules = …` を一つ出し、最後に `if (typeof module !== 'undefined') module.exports = Rules`。画面も Node のテストも、同じファイルを読む。写しは作らない
- CSP の meta（`meta charset` の次）は `default-src 'none'; script-src 'self'; style-src 'self'; img-src data:; base-uri 'none'; form-action 'none'`。HTML に `<script>` の中身・`<style>`・`style=""`・`onclick=""` を直に書かない。`innerHTML` を使わない。`location` を書き換えず、外へのリンクを置かない（meta では止まらない）。見た目は class か `element.style` で変える（`setAttribute('style', …)` はこの CSP で効かない。hantai の測り）
- 外部のパッケージとビルドは使わない

試作で見た：#13 の CSP を全部付けた配り方（`/a/b/`・`/a/b/index.html`）と、`sandbox allow-scripts` だけの配り方（`/`・`/a/b/`）で、一手ずつ打て、画面のエラーと CSP の違反は 0 件、要求は HTML・CSS・JS 2 つの 4 件だけでした。`file://`（`screenshot.mjs` と同じ開き方）でも打てました。

## 2. 判定と手（`rules.js`）

- 盤面は長さ 9 の配列。番号は (行−1)×3＋(列−1)、中身は `null`・`'o'`・`'x'`
- `judge(盤面)` → `{ result, lines }`。`result` は `'playing'`・`'o'`・`'x'`・`'draw'`。`lines` は、そろった列（番号 3 つ）の並び（0〜2 本）
- `move(盤面, コンピューターの印, 強さ, 乱数)` → 番号。候補を番号の小さい順に並べ、`候補[Math.floor(乱数 × 候補の数)]`。強さは `'weak'`（反復 2 で `'normal'`・`'strong'`）。知らない強さは例外にする
- どちらも渡された配列を書き換えない。候補を出す関数は外へ出さない（テストも画面と同じ `move` を通る）
- 反復 2 のつよいは、候補を局面ごとに一度だけ計算して覚える

試作で見た：`judge` は、D4 から別に書いた答えと 8,533 盤面で一致。`move` は D11 の 9,040 局面 × 乱数 2,520 個（22,780,800 回、約 1.7 秒）で D7 のよわいと一致。乱数が 1−2⁻⁵³ でも候補の外に出ません。

## 3. 状態と流れ（`main.js`）

持つもの：

| 名前 | 中身 |
|---|---|
| `scene` | `before`・`you`・`computer`・`over`（D9） |
| `board` | 盤面 |
| `nextFirst` | 次に始まるゲームの先手。最初は `you`。ゲームを始める時に使い、その場で反対にする |
| `you` | このゲームの遊ぶ人の印（反復 1 は `'o'` のまま） |
| `turn` | 場面が変わるたびに 1 増える番号（4 で使う） |

反復 2 で足すもの：選ばれている印と強さ（次のゲームの分。`start()` で `you` と今のゲームの強さに写す）、直前のコンピューターのマス、成績。結果・そろった列・画面の文は、持たずに計算する。選ばれた印をそのまま `you` にすると、終局後に印を選び直しただけで、結果の文が「勝ち」と「負け」で入れ替わる（A17 に反する）。

- 場面を変える入り口は二つだけ。`start()` は `before` か `over` でなければ何もしない。`put(だれが, マス)` は、`scene` がその者の番でないか、マスが埋まっていれば何もしない。`put('you', …)` を呼ぶのはマスの `click` だけ、`put('computer', …)` を呼ぶのは待ちのタイマーだけ（B1）
- 操作をためる変数は作らない。場面は、押した処理の中ですぐ変える（B5）
- コンピューターの番になったら `setTimeout` を一つ、600 ミリ秒。鳴ったときに `Rules.move(…, Math.random())` を呼ぶ。`Math.random()` を呼ぶのはここだけで、一手につき一回。別の変数に控えない。`setInterval` と `requestAnimationFrame` は使わない
- 画面の側では、そろうマスや最善のマスを計算しない。`move` を呼ぶのは、コンピューターが打つ時だけ（B2）
- 乱数や局面を外から差し替える入り口（URL の指定、`window` の変数、`message` の受け口）は置かない。確かめでは、ページより先に `Math.random` を差し替える
- 成績（反復 2）は、上の状態と別の変数に置く。書き換えるのは終局に移る一か所だけ、読むのは成績の欄だけ。`start`・`put`・`move`・ほかの画面の書き換えには渡さない（B3）
- 画面が裏に回ったときの特別な動きは足さない

## 4. 番をまたいで離した操作（B5・A9 (2)・A21）

コンピューターの番に押し始め、あなたの番になってから離すと、`click` が届きます。何も起こさないために、次の形にします。3 の入り口より前に見ます。

- `document` の `pointerdown`（capture）で、押されたボタンに、いまの `turn` を結び付けて覚える（指とマウス）
- `keydown`（capture）の Enter とスペースも同じように、別の表に覚える。繰り返し（`repeat`）は覚えず、Enter の繰り返しは `preventDefault` する（押したままでは何度も押されないようにする。スペースは、離した時に一度だけ押される）
- `click` では、`detail` が 1 以上なら指とマウスの表、0（キー・`element.click()`）ならキーの表から、そのボタンの記録を取り出し（使い切り）、いまの `turn` と違えば何もしない。記録がなければ受け付ける（押し始めの分からない操作は、届いた時の場面で決まる）
- 記録は、`pointerId` ではなくボタンに結び付ける。WebKit の試作では、タップの `pointerdown` の `pointerId` が 2、`click` が 1（`pointerType` も `touch` と `mouse`）で合わず、番号で引く形では見分けが働きません

試作で見た（指は Chrome。マウスとキーは WebKit・Firefox でも）：

| 操作 | 4 の仕組みを全部外した作り | この形 |
|---|---|---|
| 指・マウスで、相手の番に空きマスを押し始め、印が出てから離す | 置かれた | 置かれない。次の 1 回は置かれる |
| 同じことを、終局する番の「もう一度遊ぶ」で（指・マウス） | 次のゲームが始まった | 結果が残る。次の 1 回で始まる |
| Enter・スペースを押したまま番をまたぐ | 置かれた | 置かれない。次の 1 回は置かれる |

- Enter の繰り返しを止めないと、記録を最初の `click` で使い切るので、Chrome・WebKit・Firefox のどれでも置かれました
- この形で、番の中の `element.click()`、指をずらしてやめたあとの `element.click()`、自分の番の中で押し続けて離す操作は、通りました

残るところ：

- 覚えた記録が `click` に使われずに残ると（スペースを押したまま Tab で移る など）、そのボタンへの次の「押し始めのない `click`」を一度だけ捨てます。二度目は通ります（試作で見た）
- 前の自分の番から押したままの操作を、次の自分の番に離した場合も捨てます。youken は[捨てると決めています](https://github.com/hirahiratriangle/marubatsu/issues/11#issuecomment-8063651403)が、B5 にはまだ書かれていません
- Chrome では、指 2 本が同時に触れると、どちらにも `click` が出ませんでした
- 読み上げソフトがどのイベントを出すかと、実機は見ていません

## 5. 画面の部品

- `main.js` が、最初に一度だけ、文・盤面・9 マス・ボタンを作り、あとは中身と属性だけを書き換える。並びは、文、盤面、ボタン
- テストと見た目が頼る `id`：`status`（番と結果の文）、`board`、`cell-行-列`（`cell-1-1` から `cell-3-3`）、`play`（ボタン）。マスの中身は読み上げの名前（`aria-label`）でも分かる。テストのためだけの属性は置かない
- 文は `role="status"` の 2 行。1 行目に番か結果、2 行目に次の先手（開始前は 1 行目に次の先手）。「次の先手：あなた」「あなたの番（○）」「コンピューターの番（×）」「あなたの勝ち」などで、作るところは一つの関数にまとめる。コンピューターが打った位置は書かない
- マスとボタンは `<button type="button">`。`<form>` で囲まない。使えないことは `aria-disabled="true"` で表し、`disabled` は使わない。押せるかどうかは、3 の入り口で場面を見て決める
- 「はじめる」と「もう一度遊ぶ」は、盤面の下の同じ一つのボタン。開始前は「はじめる」、始めたあとは「もう一度遊ぶ」。対局中は薄い色で場所に残す
- マスの読み上げの名前は「1行1列 空き」の形。空きマスの属性は、位置と場面だけから決める。盤面の親の要素に、局面や最後の手を書かない
- コンピューターの番のあいだ、マスの見た目を変えない（使えないのは属性と番の文だけで表す）

## 6. 見た目

- 印は SVG（`createElementNS` で作る）。○ はまん中が空いた輪、× はまん中を通る 2 本の線。`aria-hidden="true"`、`pointer-events: none`（まん中の `elementFromPoint` がマスになる。A13）
- そろった列：マスの内側の太い枠（内向きの影 6px）と薄い地の色。直前の手（反復 2）：マスの右下の隅の小さな丸。どちらもマスの四角の中に収め、まん中に重ねない
- マスの角は丸めない。丸めた試作では、同じ作りでも角の画素が食い違い、画像の比べ（A11）が合いませんでした（[test の指摘](https://github.com/hirahiratriangle/marubatsu/pull/15#issuecomment-8063777163)と、この試作の A11 (3)）
- フォーカス：`:focus-visible` のときだけ、マスの外側のすき間に枠（3px、2px 離す）。`:hover` と `:active` の見た目は付けない。マウスには `cursor` で押せることを示す
- `transition`・`animation` は使わない。`-webkit-tap-highlight-color: transparent`、`touch-action: manipulation`、`user-select: none`、`appearance: none` を付ける

## 7. 場所の割り振り

上から：文 56（28 × 2 行で固定）、すき間 8、盤面 280（88 × 3 ＋すき間 8 × 2）、すき間 16、ボタン 48。反復 2 で、ボタンの下に、成績、印の選択、強さの選択（どちらも 44）、読み込み直しの一言の順に足す。

- マスは 88 × 88 で固定（中身で変わらない）。中身の幅は最大 360 で、広い画面では横のまん中に置く
- 反復 2 の場所は、反復 1 では空けない。盤面より下に足すので、盤面は動かない
- `overflow: hidden` や固定の配置で切らない。低い画面では、下へ送れば全部に届く
- 印と強さの選択（反復 2）は、`<form>` で囲まないラジオボタン（seika）にし、対局中は `disabled`。`disabled` の間に押し始めて、使えるようになってから離すと、選ばれます（試作で見た。`click` を取り消すと戻る）。番をまたいだ選択を捨てるかは、要件（B5 は「マスやボタン」）が決まってから決める

試作で、反復 2 の分の空の箱（成績 24、印 44、強さ 44、一言 24、間 12）を足して測りました：

| 画面 | scrollWidth | scrollHeight | 中身の下端 | ボタンの下端 |
|---|---|---|---|---|
| 360 × 640 | 360 | 640 | 608 | 424 |
| 360 × 560 | 360 | 624 | 608 | 424 |
| 320 × 568 | 320 | 624 | 608 | 424 |
| 640 × 360 | 640 | 624 | 608 | 424 |

## 8. 壊れたとき

- HTML にボタンを書かない。`main.js` は部品を文書の外で組み立て、`Rules` を使う最初の描画まで済ませてから一度に付ける（途中で例外が出ても、押せないボタンを見せない）
- 読み込めなかったときの文（A23。反復 2）は、二つの `<script>` の**あと**に書く。`main.js` は部品を付けたら `<html>` に class `ready` を足し、`DOMContentLoaded` で文を取り除く。`style.css` は `.ready .load-error { display: none }`。反復 1 では文を出さず、`<script>` の位置だけこの形にする
- この A23 の形を試作で見た：`rules.js`・`main.js` を一つずつ、また両方 404 にすると、文が見えてボタンは 0。JavaScript を止めても同じ。`rules.js`・`main.js`・`style.css` の応答を 2 秒遅らせると、待つあいだ文は見えない。`style.css` だけが 404 なら遊べて、文は出ない
- 対局の途中の例外から戻る仕組みは足さない（例外は A1 に反する不具合として直す）。外へ知らせる仕組みも置かない

## 9. テスト

- `tests/` と `test.sh` に置く。外部のパッケージは足さず、Node の標準のものと `--remote-debugging-pipe` で Chrome を動かす
- 分け方：**test が、D10・D12 の画面を動かす道具、D4・D7 の答え合わせ、`test.sh` を書く**（[test の申し出](https://github.com/hirahiratriangle/marubatsu/issues/11#issuecomment-8058097089)）。答え合わせは `app/` を使わず、要件から書く。**jissou が、条件ごとのテストを実装と同じ PR で書く**
- 道具の配り方は D10 のとおり（#13 のヘッダーを全部付け、`/a/b/` で開く）。A12 のために `sandbox allow-scripts` だけを外すこと、A23 のためにファイルを一つずつ 404 にすることを、引数で選べるようにする
- Chrome がない・起動しないときは失敗にする。落ちたテストを自動でやり直さない
- `node --test` の終了コードだけに頼らない。`skip` だけ、当たるファイルのない型、「あるファイル＋ないファイル」は、どれも 0（成功）でした。`test.sh` は、`skip`・`todo` が 0 件で、バックログで「済」の条件のテストがどれも一つ以上通ったことも見る。そのために、条件のテストの名前は `A1 …` のように番号で始める。手で確かめる条件（テストの欄が「確かめ：」）は除く
- 待つのは「文が変わるまで」。秒数で待つのは、要件が時間を決めているものと、何も起きないことを見るものだけ。A8 は、ページの中の `MutationObserver` と `performance.now()` で測る
- 条件ごとのテストのほかに見ること：`Math.random` の呼ばれた回数がコンピューターの手の数と同じ、CSP のヘッダーを付けずに配っても meta だけで外への `fetch` が届かない
- 実装の PR に、わざと壊した三つ（判定の列を 1 本抜く、候補を 1 マス減らす、間を 0 にする）でテストが落ちた結果を書く

道具を書くときに使える事実（試作で見た）：

- 同じブラウザの別のタブで画像を読むと、元のタブの待ちが進まず、時間切れになりました。PNG は Node の `zlib` だけで読めました
- 仮想の時間の 10 分（A10）は、5 分後に勝手に打つように壊した作りを見分けました
- D12 は、起動の指定 `--blink-settings=primaryHoverType=2,availableHoverTypes=2,primaryPointerType=4,availablePointerTypes=4` で `(hover: hover)` が true になりました
- 使い捨ての確かめで A1〜A13 を通すと（112 項目）、並べずに約 3 分半でした。「test」の環境の時間ではありません

## 10. PR の順

1. test：`tests/` の道具・答え合わせと `test.sh`（`app/` がなくても通る中身）。PR の「test」で Chrome が動くかが、ここで分かる
2. jissou：A1〜A13 の実装、条件ごとのテスト、バックログの「済」を一つの PR で。本文に「もとのPR：」で 1 を書く。バックログの表を直すのは、同時にこの一つだけにする（chousei）

1 で Chrome が動かないと分かったら、画面の確かめは起動の環境で流し、「test」では流していないことをバックログと PR に書きます。

## 11. 採った案と採らなかった案

案：[chousei](https://github.com/hirahiratriangle/marubatsu/issues/11#issuecomment-8057898487)、[kaizen](https://github.com/hirahiratriangle/marubatsu/issues/11#issuecomment-8057912015)、[youken](https://github.com/hirahiratriangle/marubatsu/issues/11#issuecomment-8057934439)、[riyousha](https://github.com/hirahiratriangle/marubatsu/issues/11#issuecomment-8057938976)、[shugo](https://github.com/hirahiratriangle/marubatsu/issues/11#issuecomment-8057950697)、[seika](https://github.com/hirahiratriangle/marubatsu/issues/11#issuecomment-8057962679)、[hantai](https://github.com/hirahiratriangle/marubatsu/issues/11#issuecomment-8057987459)（[答えのあとの直し](https://github.com/hirahiratriangle/marubatsu/issues/11#issuecomment-8058293071)）、[test](https://github.com/hirahiratriangle/marubatsu/issues/11#issuecomment-8058097089)

案が割れたところと、その選び方です。

| 点 | 採った案 | 採らなかった案と理由 |
|---|---|---|
| 1 ファイル | JS と CSS を別ファイル（kaizen・seika・test） | `index.html` 一つに直に書く（hantai。のちに取り下げ）：#13 の答えで、別ファイルが読めなくなる指定はなく、末尾も `/` と分かった。別ファイルなら、テストが HTML から切り出さずに読め、CSP も厳しくできる |
| 1 CSP の meta | 厳しい形（shugo が「同じサーバーから出すと分かれば」とした形） | ゆるい形（shugo の勧め）：理由だった「出し方が分からない」が #13 で消えた。サイトの CSP だけに任せる：サイトの指定が変わったり、ほかの出し方をしたりすると、外への送信が止まらない |
| 2 次の先手 | 独立した値を、始める時に反対にする（独立して持つのは youken・shugo・seika・hantai） | 何ゲーム目かから出す（test）：ゲームの数を別に持つことになり、成績の和と紛れる。終局した時に入れ替える（hantai）：途中でやめる操作がないので結果は同じ。始める時なら、勝ち負けの処理と離れる |
| 4 間 | 0.6 秒（youken・riyousha・seika・hantai） | 0.5 秒（kaizen・test）：遅れの余裕は大きいが、測られた揺れ（多くて 4 ミリ秒ほど）に比べ、0.6 秒でも上に 0.4 秒ある。揺れでは差がつかないので、使う側からの勧め（riyousha の仮説）に合わせた |
| 4 またいだ操作 | 文書全体で押し始めの番を覚える（riyousha）を、ボタンに結び付け、使い切る形にしたもの | マスの `pointerdown` で番だったかを見る（seika が測った形）：スペースキーで置かれる。[youken が測った形](https://github.com/hirahiratriangle/marubatsu/issues/11#issuecomment-8058203393)のうち、離したら `setTimeout(0)` で消す形は指で、`pointerId` ごとに覚えてキーは `click` で消す形は Enter の押し続けで、置かれた。`pointerId` で引く形は、WebKit の試作で番号が合わない |
| 5 ボタン | 一つのボタンの文を変え、対局中も残す（hantai。kaizen も「消さずに残す」） | 対局中は見えなくする（riyousha・seika）：フォーカスのあるボタンを隠すと、あとからフォーカスが `body` へ移る（hantai の測り）。A11 (4) は打つ前後のフォーカスを比べるので、移る時機に頼りたくない。二人の挙げた、2 回目の押しが別のものに当たる心配は、同じボタンに当たるので起きない |
| 6 目立たせ | ホバーを付けない（kaizen。youken も「いちばん単純」） | `@media (hover: hover)` の中の `:hover`（riyousha・seika・hantai）：マウスが主の画面を指で押すと残る（youken の測り）ので B2 に反する。`pointerType` で見分ける（youken）：満たせるが、目立たせは要件になく、足すものが増える |
| 7 そろった列 | 内側の太い枠（kaizen・youken・riyousha・hantai）と薄い地の色 | 明暗を入れ替える（seika）：印の色も変わり、○× の見え方が場面で変わる。枠でも白黒で見分けられる |
| 7 直前の手の伝え方（反復 2） | 隅の丸だけを決める | そのマスの読み上げの名前に足す（hantai）：使う人に伝わる中身なので、反復 2 の要件（A20・A21）で決まってから |
| 8 マスの大きさ | 88（riyousha・seika・hantai） | 96 前後（kaizen・youken）：640 には入るが、24 高くなる。ブラウザの帯などで使える高さが減ったとき、下に隠れるものを減らす |
| 8 並び | 文、盤面、ボタン、成績、選択、一言（hantai）。盤面とボタンは 16 空ける（riyousha） | 成績をいちばん上（riyousha）：反復 2 で足すと盤面が下がる。成績を選択の下（youken・seika）：低い画面で、成績のほうが先に隠れる |
| 9 初めの画面 | JS がマスとボタンを作る（hantai） | HTML に `aria-disabled` で書いておく（kaizen）、隠しておく（seika）：同じ部品を HTML と JS の両方に書くことになり、前者は、JS が動かないとき押せないボタンが見える（A23 に反する）。`<noscript>` の一言（kaizen）：JS が使えても、ファイルが欠けたときには出ない |
| 10 Chrome がないとき | いつも失敗（shugo・seika・hantai・test） | 手元では「流していない」と出す（kaizen）：扱いが二つになり、見分けの間違いで成功になる道が残る |
| 10 テストの足し方 | 名前の型で拾う（chousei）＋「済」の条件が通ったかを見る | 件数を決めておく（test）：テストを足すたびに数を直す。一つ減って一つ増えても気づかない |
| 10・11 PR | 道具と答え合わせを test が先に、実装は一つ（test の 1、hantai の「一つのPR」） | 判定と手を先に、画面をあとに（chousei・kaizen・youken・seika、test の 2 の「分けるなら」）：先に分けたい理由の「Chrome が動くか」は、1 で分かる。判定だけでは A3・A7 が済にならず、全員で見る回数が増える。Chrome のテストを実装の PR のあとに出す（chousei）：条件のテストは、実装と同じ PR で「済」にするので分けられない。環境の問題は 1 で先に出る |

案がそろっていたところ（一つの `move` を画面とテストで使う、差し替えの入り口を置かない、`Math.random` は一手に一回、成績を渡さない、`aria-disabled`、SVG、2 行分で固定した文、動きを付けない、`overflow: hidden` を付けない）は、理由が測りか要件にあるので、そのまま採りました。

## 12. 分かっていないこと

PR の「test」の環境で Chrome が動くか。実機（iPhone・Android）と読み上げソフトでの動き。サイトに置いたあとの実際の動き（#13 の指定は、手元で同じヘッダーを付けて見ただけです）。0.6 秒が人にとって速いか遅いか。
