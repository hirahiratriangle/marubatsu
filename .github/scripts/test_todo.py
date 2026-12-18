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

print(f"{ok + len(ng)}件中 {ok}件が想定どおり")
for x in ng:
    print("NG", x)
sys.exit(1 if ng else 0)
