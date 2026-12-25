#!/usr/bin/env python3
"""backlog.py の確かめ。  python3 .github/scripts/test_backlog.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backlog  # noqa: E402

ok, ng = 0, []


def case(name, got, want):
    global ok
    if got == want:
        ok += 1
    else:
        ng.append(f"{name}：{got!r} ≠ {want!r}")


REQ = """# 要件
## ルール
- D2 勝ち：3つ並ぶこと
- B3 空のマスにだけ置ける
## 受け入れ条件
- A1（D2）勝ちを判定できる
- A2（B3）空のマスに置ける
  埋まったマスは変わらない
- A12選べる
## 要確認
- A1 について確かめる
"""
HEAD = "| 条件 | 優先 | 反復 | 状態 | 実装 | テスト | 印 |\n|---|---|---|---|---|---|---|\n"
texts, order = backlog.items_of(REQ)
M = {k: backlog.mark_of(k, texts) for k in order}


def back(*rows):
    return HEAD + "".join("| " + " | ".join(r) + " |\n" for r in rows)


def done(k, mark=None, impl="app/a.js", test="tests/a.js"):
    return (k, "1", "1", "済", impl, test, mark or M[k])


def todo(k):
    return (k, "1", "", "未", "", "", "")


def probs(req, b, exists=None):
    return backlog.check({1: req}, {1: b} if b is not None else {}, exists)[1]


case("受け入れ条件の見出しの下だけを読む", order, ["A1", "A2", "A12"])
case("続きの行も条件の文に入れる", "埋まったマス" in texts["A2"], True)
ALL = back(done("A1"), done("A2"), done("A12"))
case("印が合えば食い違いはない", probs(REQ, ALL)["problems"], [])
case("未の行は印がなくてよい", probs(REQ, back(todo("A1"), todo("A2"), todo("A12")))["problems"], [])
case("条件の文が変わると古いまま", probs(REQ.replace("空のマスに置ける\n", "空のマスにだけ置ける\n"), ALL)["stale"], ["A2"])
case("続きの行が変わっても古いまま", probs(REQ.replace("変わらない", "選べない"), ALL)["stale"], ["A2"])
case("引いたルールが変わっても古いまま", probs(REQ.replace("3つ並ぶ", "4つ並ぶ"), ALL)["stale"], ["A1"])
case("空白だけの違いは変更とみなさない", probs(REQ.replace("選べる", " 選べる "), ALL)["stale"], [])
case("変わった条件を未に戻せば通る",
     probs(REQ.replace("3つ並ぶ", "4つ並ぶ"), back(todo("A1"), done("A2"), done("A12")))["problems"], [])
case("足した条件がバックログになければ止める", len(probs(REQ, back(done("A1"), done("A2")))["problems"]), 1)
case("なくした条件が残っていれば止める", len(probs(REQ.replace("- A12選べる\n", ""), ALL)["problems"]), 1)
case("済なのに実装とテストが空なら止める",
     len(probs(REQ, back(done("A1", impl="", test=""), done("A2"), done("A12")))["problems"]), 2)
case("ファイルがなければ止める", len(probs(REQ, ALL, lambda p: p != "tests/a.js")["problems"]), 3)
case("手で確かめる条件はテストの場所がなくてよい",
     probs(REQ, back(done("A1", test="確かめ：画面を撮る"), todo("A2"), todo("A12")), lambda p: p == "app/a.js")["problems"], [])
case("知らない状態は止める", len(probs(REQ, back(("A1", "1", "1", "途中", "", "", ""), todo("A2"), todo("A12")))["problems"]), 1)
case("同じ番号が 2 つあれば止める", len(probs(REQ, back(todo("A1"), todo("A1"), todo("A2"), todo("A12")))["problems"]), 1)
case("バックログのない要件は知らせるだけ", probs(REQ, None)["problems"], [])
case("要件のないバックログは止める", len(backlog.check({}, {3: back(todo("A1"))})[3]["problems"]), 1)
case("ファイルの場所はいくつでも書ける", backlog.paths_of("`app/a.js`、`app/b.js`"), ["app/a.js", "app/b.js"])

HOW = """## 受け入れ条件
- A1（R1）空のマスに置ける
  確かめ方：空のマスと埋まったマスを押して、盤面を比べる
- A2 成績で手が変わらない
- A3 選べる
  確かめ方：
"""
case("確かめ方のない条件と、中身のない確かめ方を見つける", backlog.without_how({5: HOW, 6: HOW}, {5: ""}), {5: ["A2", "A3"]})
case("確かめ方を変えると印が変わる", backlog.mark_of("A1", backlog.items_of(HOW)[0]) != backlog.mark_of("A1", backlog.items_of(HOW.replace("比べる", "見る"))[0]), True)

print(f"{ok + len(ng)}件中 {ok}件が想定どおり")
for x in ng:
    print("NG", x)
sys.exit(1 if ng else 0)
