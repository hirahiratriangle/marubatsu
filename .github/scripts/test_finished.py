#!/usr/bin/env python3
"""finished.py の確かめ。GitHub は読まない。  python3 .github/scripts/test_finished.py"""
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import finished  # noqa: E402

N = ["a", "chousei"]
T = lambda h: datetime(2026, 12, 18, h, 0, tzinfo=timezone.utc)  # noqa: E731
A, C = (T(1), "【a】作業を終えた"), (T(2), "【chousei】作業を終えた")
ALL = (T(3), "【chousei】10体全員が「作業を終えた」と書きました")
ok, ng = 0, []


def case(name, got, want):
    global ok
    if got == want:
        ok += 1
    else:
        ng.append(f"{name}：{got!r} ≠ {want!r}")


def it(num, title, said=(), pr=False, state="closed", human=True):
    return {"number": num, "title": title, "said": list(said), "pr": pr, "state": state, "closed_by_human": human}


def nums(*items):
    return finished.finished(N, list(items))[0]


goal = it(1, "作る", [A, C, ALL])
case("全員の宣言と、そろったことがあれば終わり", nums(goal), [1])
case("宣言が足りなければまだ", nums(it(1, "作る", [C, ALL])), [])
case("そろったことが書かれていなければまだ", nums(it(1, "作る", [A, C])), [])
case("そろったことのあとに宣言があればまだ", nums(it(1, "作る", [C, ALL, (T(4), "【a】作業を終えた")])), [])
case("部隊の PR が開いていればまだ", nums(goal, it(2, "【a】直す", pr=True, state="open")), [])
case("人間の PR が開いていても止めない", nums(goal, it(2, "一式を上げる", pr=True, state="open")), [1])
case("閉じた PR は止めない", nums(goal, it(2, "【a】直す", pr=True)), [1])
case("開いている作りたいものは終わっていない", nums(it(1, "作る", [A, C, ALL], state="open")), [])
case("受け入れずに閉じたものは数えない", nums(it(1, "作る", [A, C, ALL], human=False)), [])
case("エージェントの Issue は数えない", nums(it(1, "【a】反復", [A, C, ALL])), [])

# 制作の始まりと終わり
def goal_of(num, start, said=(), **k):
    return dict(it(num, "作る", said, **k), created=T(start), closed=T(9))


gs = finished.goals(N, [goal_of(1, 0, [A, C, ALL]), goal_of(5, 5, state="open"), goal_of(6, 8, human=False), dict(it(2, "【a】直す"), created=T(0))])
case("終わりは、そろったことを書いた時", [(g["number"], g["end"]) for g in gs], [(1, T(3)), (5, None), (6, T(9))])
at = lambda h: (finished.goal_at(gs, T(h)) or {}).get("number")  # noqa: E731
case("その時刻の制作", [at(2), at(4), at(6)], [1, None, 5])
case("重なれば、あとから始まったもの。終われば戻る", [at(8), at(10)], [6, 5])

print(f"{ok + len(ng)}件中 {ok}件が想定どおり")
for x in ng:
    print("NG", x)
sys.exit(1 if ng else 0)
