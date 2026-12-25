#!/usr/bin/env python3
"""todo.py の計算（compute）の確かめ。GitHub は読まない。  python3 .github/scripts/test_todo.py"""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import todo  # noqa: E402

N = ["a", "b", "c"]
T = lambda h: datetime(2026, 12, 18, h, 0, tzinfo=timezone.utc)  # noqa: E731
NOW = T(12)
ok = 0
ng = []


def case(name, got, want):
    global ok
    if got == want:
        ok += 1
    else:
        ng.append(f"{name}：{got!r} ≠ {want!r}")


def pr(num, title, said, last, base="develop", state="open"):
    return {"number": num, "title": title, "state": state, "pr": True, "base": base, "said": said,
            "last_commit": last, "created": T(0), "closed_by_human": False}


def issue(num, title, said, state="open", human_closed=False):
    return {"number": num, "title": title, "state": state, "pr": False, "base": None, "said": said,
            "last_commit": None, "created": T(0), "closed_by_human": human_closed}


# 立場：出した者以外で、最後のコミットのあとに表していない者
td, _ = todo.compute(N, [pr(1, "【a】作る", [(T(2), "【b】賛成"), (T(4), "【c】反対")], T(3))], NOW)
case("最後のコミットより前の立場は数えない", [x[:5] for x in td["b"]], ["立場を表す"])
case("出した者には立場がない", any(x.startswith("立場") for x in td["a"]), False)
case("反対があれば出した者が応える", any(x.startswith("反対に応える") for x in td["a"]), True)
case("立場を表した者には何もない", td["c"], [])

# マージできる
td, _ = todo.compute(N, [pr(2, "【a】作る", [(T(4), "【b】賛成"), (T(5), "【c】意見なし")], T(3))], NOW)
case("全員が表し反対0賛成1以上ならマージできる", [x[:6] for x in td["a"]], ["マージできる"])
td, _ = todo.compute(N, [pr(3, "【a】作る", [(T(4), "【b】意見なし"), (T(5), "【c】意見なし")], T(3))], NOW)
case("賛成がなければマージできない", td["a"], [])
td, _ = todo.compute(N, [pr(4, "【a】受け入れ", [(T(4), "【b】賛成"), (T(5), "【c】賛成")], T(3), base="main")], NOW)
case("main へのPRはマージできるに出さない（人間がマージする）", td["a"], [])
td, _ = todo.compute(N, [pr(5, "【a】作る", [(T(4), "【b】反対"), (T(5), "【b】賛成"), (T(5), "【c】賛成")], T(3))], NOW)
case("同じ者の最後の立場を数える", [x[:6] for x in td["a"]], ["マージできる"])

# 宛先
td, _ = todo.compute(N, [issue(6, "【a】問い", [(T(1), "【a】【宛先：b】どうですか")])], NOW)
case("宛先に応えていなければ応える", [x[:3] for x in td["b"]], ["応える"])
td, _ = todo.compute(N, [issue(7, "【a】問い", [(T(1), "【a】【宛先：b】どうですか"), (T(2), "【b】こうです")])], NOW)
case("宛先の者がそのあと書いていれば何もない", td["b"], [])
td, _ = todo.compute(N, [issue(8, "【a】問い", [(T(1), "【a】【宛先：b】どうですか")], state="closed")], NOW)
case("閉じた場所の宛先は数えない", td["b"], [])

# 自分が出したものへの意見
td, _ = todo.compute(N, [issue(9, "【a】提案", [(T(1), "【a】出しました"), (T(2), "【b】意見です")])], NOW)
case("自分が最後に書いたあとの意見を読む", [x[:5] for x in td["a"]], ["意見を読む"])

# 作業を終えた
said = [(T(1), "【a】作業を終えた"), (T(2), "【b】作業を終えた")]
td, _ = todo.compute(N, [issue(10, "作る", said, state="closed", human_closed=True)], NOW)
case("まだ書いていない者だけ", ([x[:9] for x in td["c"]], td["a"], td["b"]), (["作業を終えたと書く"], [], []))
td, _ = todo.compute(N, [issue(11, "【a】エージェントの Issue", [], state="closed", human_closed=True)], NOW)
case("エージェントの Issue は対象外", td["c"], [])
N2 = ["a", "chousei"]
td, _ = todo.compute(N2, [issue(12, "作る", [(T(1), "【a】作業を終えた"), (T(2), "【chousei】作業を終えた")], state="closed", human_closed=True)], NOW)
case("全員そろったら chousei が書く", [x[:5] for x in td["chousei"]], ["全員の宣言"])

# 人間の指示
_, shared = todo.compute(N, [issue(13, "作る", [(T(0), "本文"), (T(3), "追加です")])], NOW)
case("開いている人間の Issue の人間のコメントを全員に出す", any(s.startswith("人間の指示") for s in shared), True)
case("名乗りのない題は人間", todo.author_of("作る"), None)
case("宛先から始まるものは人間ではない", todo.author_of("【宛先：a】です"), "?")

# バックログと反復（事実だけ）
REQ = "## 受け入れ条件\n- A1 置ける\n- A2 勝てる\n"
mark = todo.backlog.mark_of("A1", todo.backlog.items_of(REQ)[0])
row = lambda m: f"| A1 | 1 | 1 | 済 | a.js | t.js | {m} |\n| A2 | 2 | | 未 | | | |\n"  # noqa: E731
goal = issue(20, "作る", [])
fine = todo.backlog.check({20: REQ}, {20: row(mark)})
case("済の数と残りの条件", todo.progress([goal], fine), ["バックログ #20：済 1/2、残り A2"])
case("古いままの条件", todo.progress([goal], todo.backlog.check({20: REQ}, {20: row("0000000")})),
     ["バックログ #20：済 1/2、残り A2、古いまま A1"])
case("閉じた作りたいもののバックログは出さない", todo.progress([issue(20, "作る", [], state="closed")], fine), [])
loop = issue(21, "【youken】反復 1：置ける", [(T(1), "【test】確かめ：動いた"), (T(2), "【seika】賛成"), (T(3), "【kaizen】振り返り：よい")])
case("反復の確かめと振り返り", todo.progress([loop], {}), ["反復 #21：確かめを書いた test、振り返り 済"])
case("閉じた反復は出さない", todo.progress([dict(loop, state="closed")], {}), [])

# 運用記録（kiroku）：受け入れのあとに書き、マージされてから作業を終える
NK = ["a", "kiroku"]
closed = issue(30, "作る", [(T(1), "【a】作業を終えた")], state="closed", human_closed=True)
rec = lambda **k: dict(pr(31, "【kiroku】運用記録：#30 作る", [(T(4), "【a】賛成")], T(3)), **k)  # noqa: E731
head = lambda *x: [y.split("：")[0] for y in todo.compute(NK, list(x), NOW)[0]["kiroku"]]  # noqa: E731
case("受け入れのあと、まず運用記録を書く", head(closed), ["運用記録を書く"])
case("記録のPRが開いているあいだは、終えたと書かない", head(closed, rec()), ["マージできる"])
case("記録がマージされたら、作業を終えたと書く", head(closed, rec(state="closed", merged=True)), ["作業を終えたと書く"])
case("マージされずに閉じた記録は、ないものとみなす", head(closed, rec(state="closed")), ["運用記録を書く"])
case("別の番号の記録は数えない", head(closed, rec(title="【kiroku】運用記録：#3 作る", state="closed", merged=True)), ["運用記録を書く"])
case("終えた kiroku には出さない", head(dict(closed, said=closed["said"] + [(T(2), "【kiroku】作業を終えた")])), [])

# 止まっているもの
old = dict(issue(32, "【a】相談", [(T(0), "【a】本文")]), labels=["意見割れ"])
case("ラベルと、動いていない日数", todo.compute(N, [old], datetime(2026, 12, 21, 1, 0, tzinfo=timezone.utc))[1],
     ["開いている Issue：#32「【a】相談」（a）［意見割れ］、最後の書き込みから 3 日"])
case("1 日たっていなければ日数を出さない", "最後の書き込み" in todo.compute(N, [old], NOW)[1][0], False)

# 考える工程の相談（第6条17）：問いは T(1)。案は互いを見ずに書き、往復が一つ終わったら担当がまとめる
ask = issue(40, "【a】相談：25 成績の表示", [(T(1), "考えるべき点と事実"), (T(3), "【b】案：保存しない")])
ask["created"] = T(1)
td, sh = todo.compute(N, [ask], NOW, prev_round=T(0))
case("往復の途中：まだ書いていない者に案を書くを出す", [x[:4] for x in td["c"]], ["案を書く"])
case("往復の途中：書いた者には出さない", [x for x in td["b"] if x.startswith("案を書く")], [])
case("往復の途中：担当にまとめるは出さない", [x for x in td["a"] if x.startswith("まとめる")], [])
case("全員の欄に事実", sh[0], "相談 #40「【a】相談：25 成績の表示」：担当 a、案を書いた b、案を書く往復の途中")
td, sh = todo.compute(N, [ask], NOW, prev_round=T(2))
case("往復が済んだ：担当にまとめる", [x[:4] for x in td["a"] if x.startswith("まとめる")], ["まとめる"])
case("往復が済んだ：案を書くは出さない", [x for x in td["c"] if x.startswith("案を書く")], [])
td, sh = todo.compute(N, [ask], NOW, prev_round=None)
case("前の往復が分からなければ、まだ途中とみる", [x[:4] for x in td["c"]], ["案を書く"])
merged = pr(41, "【a】計画のPR：成績の表示", [(T(4), "相談の結果をまとめた。Closes #40")], T(4))
td, sh = todo.compute(N, [ask, merged], NOW, prev_round=T(2))
case("まとめのPRが出ていれば、まとめるは出さない", [x for x in td["a"] if x.startswith("まとめる")], [])
case("まとめのPRを事実として出す", sh[0].endswith("まとめのPR #41"), True)
case("閉じた相談は数えない", todo.compute(N, [dict(ask, state="closed")], NOW, prev_round=T(0))[0]["c"], [])

print(f"{ok + len(ng)}件中 {ok}件が想定どおり")
for x in ng:
    print("NG", x)
sys.exit(1 if ng else 0)
