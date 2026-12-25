#!/usr/bin/env python3
"""reviewers.py の確かめ。GitHub は読まない。  python3 .github/scripts/test_reviewers.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import reviewers as rv  # noqa: E402

N = ["chousei", "hantai", "jissou", "kaizen", "kiroku", "riyousha", "seika", "shugo", "test", "youken"]
ok = 0
ng = []


def case(name, got, want):
    global ok
    if got == want:
        ok += 1
    else:
        ng.append(f"{name}：{got!r} ≠ {want!r}")


def f(name, patch="+x", status="modified", **k):
    return {"filename": name, "patch": patch, "status": status, **k}


REQ = "docs/requirements/1-a.md"
light = {
    "テストだけ": [f("tests/a.js"), f("test.sh")],
    "テストとバックログ": [f("tests/a.js"), f("docs/backlog/25.md", "+| A9 | 1 | 2 | 済 |")],
    "運用記録": [f("docs/records/1.md", "+- A1 は済んだ", "added")],
    "条件を変えない要件の書き足し": [f(REQ, "@@ -5 +5 @@\n+## 反復の記録\n+- 反復 1 の結果\n+- Q3 確かめたいこと")],
}
full = {
    "動き": [f("app/app.js")],
    "テストと動き": [f("tests/a.js"), f("app/app.js")],
    "受け入れ条件を変える": [f(REQ, "@@ -5 +5 @@\n-- A1 古い\n+- A1（R1）新しい")],
    "ルールを足す": [f(REQ, "@@ -5 +5 @@\n+- B3 保存しない")],
    "確かめ方（続きの行）を変える": [f(REQ, "@@ -5 +5 @@\n+  確かめ方：二つを比べる")],
    "見出しを変える": [f(REQ, "@@ -5 +5 @@\n-## 受け入れ条件")],
    "新しい要件": [f(REQ, "+# 要件", "added")],
    "要件の差分が読めない": [f(REQ, None)],
    "設計": [f("docs/design/25-a.md")],
    "割り当ての重み": [f("docs/backlog/models.md")],
    "動きのファイルをテストへ移す": [f("tests/app.js", status="renamed", previous_filename="app/app.js")],
    "仕組み": [f(".github/workflows/test.yml")],
    "憲法": [f("CONSTITUTION.md")],
    "ルートの文書": [f("README.md")],
    "ファイルが多すぎる": [f(f"tests/{i}.js") for i in range(rv.MAX_FILES)],
    "読めない": None,
    "空": [],
}
for k, v in light.items():
    case("3体：" + k, rv.reviewers(N, "jissou", v), ["test", "hantai", "youken"])
for k, v in full.items():
    case("全員：" + k, rv.reviewers(N, "jissou", v), [n for n in N if n != "jissou"])
T = light["テストだけ"]
case("youken が出したら seika が代わる", rv.reviewers(N, "youken", T), ["test", "hantai", "seika"])
case("test が出したら seika が代わる", rv.reviewers(N, "test", T), ["hantai", "youken", "seika"])
case("全員で見る", len(rv.reviewers(N, "jissou", T, ["【hantai】全員で見る。条件に関わる"])), 9)
case("知らない名前の「全員で見る」は数えない", len(rv.reviewers(N, "jissou", T, ["【dareka】全員で見る"])), 3)
case("文の途中の「全員で見る」は数えない", len(rv.reviewers(N, "jissou", T, ["【hantai】賛成。全員で見るほどではない"])), 3)
case("エージェントが少ないときは全員", rv.reviewers(["a", "b", "test"], "a", T), ["b", "test"])
case("もとのPR", rv.bases("もとのPR：#33、#40\nCloses #5"), [33, 40])
case("もとのPR（半角のコロン）", rv.bases("- もとのPR: #7"), [7])
case("もとのPRがない", rv.bases("#33 の続き"), [])

print(f"{ok + len(ng)}件中 {ok}件が想定どおり")
for x in ng:
    print("NG", x)
sys.exit(1 if ng else 0)
