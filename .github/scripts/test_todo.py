#!/usr/bin/env python3
"""todo.py の計算（compute）の確かめ。GitHub は読まない。  python3 .github/scripts/test_todo.py"""
import json
import os
import sys
import tempfile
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

# 見る者と順番（第6条6・15）
A = ["chousei", "hantai", "jissou", "kaizen", "kiroku", "riyousha", "seika", "shugo", "test", "youken"]
who = lambda d, s: [n for n in A if any(x.startswith(s) for x in d[n])]  # noqa: E731
small = dict(pr(50, "【jissou】テストを直す（#25 A9）", [], T(3)), files=[{"filename": "tests/a.js", "patch": "+x"}], body="")
case("テストだけのPRは3体", who(todo.compute(A, [small], NOW)[0], "立場を表す"), ["hantai", "test", "youken"])
case("3体がそろえばマージできる", who(todo.compute(A, [dict(small, said=[(T(4), f"【{n}】賛成") for n in ("hantai", "test", "youken")])], NOW)[0], "マージできる"), ["jissou"])
case("見る者でない者の反対で止まる", who(todo.compute(A, [dict(small, said=[(T(4), f"【{n}】賛成") for n in ("hantai", "test", "youken")] + [(T(4), "【kiroku】反対")])], NOW)[0], "マージできる"), [])
app = dict(small, files=[{"filename": "app/a.js", "patch": "+x"}])
case("動きを変えるPRは9体", len(who(todo.compute(A, [app], NOW)[0], "立場を表す")), 9)
case("もとのPRを待つあいだは、だれにも出さない", who(todo.compute(A, [dict(app, waits=[33])], NOW)[0], "立場を表す"), [])
case("反対のあとに説明があれば、続けるかを書く", who(todo.compute(A, [dict(small, said=[(T(4), "【hantai】反対"), (T(5), "【jissou】直さない理由")])], NOW)[0], "反対を取り下げるか"), ["hantai"])


# 役目（第6条14 など）：もれると、欄が「なし」で早く終わりすぎる
def duty(items, rows=None, ok_round=T(9), rounds=()):
    backs = {25: {"rows": [dict(zip(("key", "iteration", "state"), r)) for r in rows]}} if rows else {}
    todo.hold(items, backs)
    return todo.duties(A, items, backs, NOW, ok_round, rounds)


goal = issue(25, "成績の表示を足す", [(T(0), "目的")])
it1 = lambda *said: issue(27, "【youken】反復 1：成績（#25）", list(said))  # noqa: E731
three = [(T(5), f"【{n}】確かめ：よい") for n in ("test", "riyousha", "seika")]
todo_r, done_r = [("A1", "1", "済"), ("A9", "1", "未")], [("A1", "1", "済"), ("A9", "1", "済")]
plan = dict(pr(26, "【youken】計画のPR（#25）", [], T(3)), body="")
case("計画する", who(duty([goal]), "計画する"), ["youken"])
case("計画のPRが出ていれば出さない", who(duty([goal, plan]), "計画する"), [])
case("相談を立てていれば出さない", who(duty([goal, issue(24, "【youken】相談：25 成績", [])]), "計画する"), [])
case("反復を始める", who(duty([goal], todo_r), "反復を始める"), ["youken"])
case("作る", who(duty([goal, it1()], todo_r), "作る"), ["jissou"])
case("実装のPRが出ていれば出さない", who(duty([goal, it1(), dict(small, title="【jissou】足す（#25 A9）")], todo_r), "作る"), [])
case("確かめる", who(duty([goal, it1(three[0])], done_r), "確かめる"), ["riyousha", "seika"])
case("ほかの反復の条件が残っていても確かめる", who(duty([goal, it1()], [("A1", "1", "済"), ("A9", "2", "未")]), "確かめる"), ["riyousha", "seika", "test"])
case("振り返る", who(duty([goal, it1(*three)], done_r), "振り返る"), ["kaizen"])
case("次へ", who(duty([goal, it1(*three, (T(6), "【kaizen】振り返り：よい"))], done_r), "次へ"), ["youken"])
case("受け入れのPRを出す", who(duty([goal], done_r), "受け入れのPRを出す"), ["seika"])
case("開いているPRがあれば、まだ出さない", who(duty([goal, small], done_r), "受け入れのPRを出す"), [])
acc = dict(pr(38, "【seika】受け入れ（#25）", [(T(4), f"【{n}】賛成") for n in A if n != "seika"], T(3), base="main"), labels=[], body="")
case("受け入れ待ちを付ける", who(duty([goal, acc], done_r), "「受け入れ待ち」"), ["seika"])
case("付いていれば出さない", who(duty([goal, dict(acc, labels=["受け入れ待ち"])], done_r), "「受け入れ待ち」"), [])
fix = dict(issue(39, "ボタンを上に", [(T(8), "直してほしい")]), created=T(8))
case("訂正が来たら受け入れを止める", who(duty([goal, dict(acc, labels=["受け入れ待ち"]), fix], done_r), "受け入れを止める"), ["seika"])
said25 = dict(goal, said=goal["said"] + [(T(8), "A9 は比べる形で")])
case("人間の新しいコメントは全員が読む", len(who(duty([said25], done_r, ok_round=T(7)), "人間の新しいコメント")), 10)
case("途切れずに終わった往復のあとなら出さない", who(duty([said25], done_r, ok_round=T(9)), "人間の新しいコメント"), [])
case("途切れた往復しかなければ、まだ出す", len(who(duty([said25], done_r, ok_round=None), "人間の新しいコメント")), 10)
case("進まないPR", who(duty([goal, small], todo_r, rounds=[(T(4), 2), (T(5), 1)]), "進まないPR"), ["chousei"])
case("2 往復ならまだ", who(duty([goal, small], todo_r, rounds=[(T(2), 3), (T(5), 2)]), "進まないPR"), [])
prev = dict(pr(29, "【jissou】テストを直す（#25 A9）", [], T(1), state="closed"), merged=True)
case("同じ条件の 2 本目", who(duty([goal, prev, small], todo_r), "同じ条件のPR"), ["chousei"])
case("一度書けば出さない", who(duty([goal, prev, dict(small, said=[(T(4), "【chousei】同じ条件のPRが続いている")])], todo_r), "同じ条件のPR"), [])
case("PRの上の人間のコメント", who(duty([dict(small, said=[(T(4), "直して")])]), "Issue で渡して"), ["chousei"])
stop = dict(issue(60, "【shugo】課題", [(T(3), "【shugo】第4条1のおそれ。停止中にした")]), labels=["停止中"])
case("停止中の相談は、まだ書いていない全員に", len(who(duty([stop]), "停止中の相談")), 9)
# 途中の報告（第6条18）
rep = it1((T(1), "【youken】本文"), (T(5), "【jissou】途中：\nしたこと：骨組み"))


def after(item, starts, extra=()):
    t = {n: (["作る：#27「x」"] if n == "jissou" else []) for n in A}
    sh = []
    todo.apply_pauses(t, sh, [goal, item, *extra], starts)
    return t, sh


t0, sh0 = after(rep, [T(4)])
case("報告の次の往復：ほかの 9 体が読む", who(t0, "途中の報告を読む"), [n for n in A if n != "jissou"])
case("報告の次の往復：本人は待つ", t0["jissou"], [])
case("報告の文は全員の欄に出す", "したこと：骨組み" in sh0[0], True)
t1, _ = after(rep, [T(4), T(6)])
case("その次の往復：本人が続きをする", [x[:5] for x in t1["jissou"]], ["続きをする", "作る：#2"][:1])
case("その次の往復：ほかの者には出さない", who(t1, "途中の報告を読む"), [])
case("本人が続きを書けば終わる", after(it1((T(5), "【jissou】途中：x"), (T(7), "【jissou】できた")), [T(6)])[0]["jissou"], ["作る：#27「x」"])
case("本人がPRを出せば終わる", todo.pauses([rep, dict(small, created=T(7), last_commit=T(7), said=[])], [T(6)]), [])
case("続けて 3 回なら、分けるかを問う", who(after(it1(*[(T(h), "【jissou】途中：x") for h in (3, 4, 5)]), [T(4)])[0], "仕事を分けるか"), ["chousei"])
case("返事は要りませんと書かれた宛先には、応えなくてよい", todo.compute(A, [it1((T(1), "x"), (T(2), "【seika】【宛先：test】見ました。返事は要りません"))], NOW)[0]["test"], [])
case("「反対への応え」は立場と数えない", todo.STANCE.match("【youken】反対への応え"), None)
case("立場の書き方いろいろ", [bool(todo.STANCE.match("【a】" + x)) for x in ("賛成", "賛成。よい", "反対 理由", "意見なし（読んだ）", "反対です")], [True] * 5)
case("人間の Issue の本文は、コメントに数えない", any("人間のコメント" in x for x in todo.compute(A, [goal], NOW)[1]), False)

late = todo.duties(A, [it1((T(1), "【youken】本文"))], {}, datetime(2026, 12, 21, tzinfo=timezone.utc))
case("動いていないことを書く", who(late, "動いていないこと"), ["chousei"])

with tempfile.TemporaryDirectory() as d:
    os.makedirs(os.path.join(d, "wakes"))
    rec = lambda **k: json.dumps(k)  # noqa: E731
    with open(os.path.join(d, "wakes", "2026-12-18.jsonl"), "w", encoding="utf-8") as f:
        f.write("\n".join([rec(phase="start", run_id="1", time="2026-12-18T01:00:00Z"),
                           rec(phase="end", run_id="1", rounds=2, exit="0", errors=[], round_starts=["2026-12-18T01:00:00Z", "2026-12-18T02:00:00Z"], last_round_start="2026-12-18T02:00:00Z"),
                           rec(phase="start", run_id="2", time="2026-12-18T03:00:00Z"),
                           rec(phase="end", run_id="2", rounds=2, exit="1", errors=[{"text": "limit"}], round_starts=["2026-12-18T03:00:00Z", "2026-12-18T04:00:00Z"], last_round_start="2026-12-18T04:00:00Z"),
                           rec(phase="end", run_id="0", rounds=1, exit="0", errors=[], last_round_start="2026-12-18T05:00:00Z")]))
    rows, starts = todo.rounds_of(d)
    case("途切れた起動は往復に数えず、始まりは起動の始まりで見る", rows, [(T(1), 2)])
    case("途切れた最後の往復だけを除く", starts, [T(1), T(2), T(3), T(5)])

# 1.24.0：もとのPRを待っていた往復・test が落ちたPR・中身が同じコミット
stuck = lambda it, rounds: who(todo.duties(A, [it], {}, NOW, T(9), rounds), "進まないPR")  # noqa: E731
waited = dict(pr(18, "【test】道具", [], T(1)), files=None, waits=[], body="もとのPR：#16")
case("待たないPRは、3 往復で進まない", stuck(waited, [(T(2), 2), (T(4), 2)]), ["chousei"])
case("もとのPRのマージより前の往復は数えない", stuck(dict(waited, base_merged=T(3)), [(T(2), 2), (T(4), 2)]), [])
case("マージのあとに 3 往復したら、進まない", stuck(dict(waited, base_merged=T(3)), [(T(2), 2), (T(4), 3)]), ["chousei"])
case("マージのあとにコミットしたら、コミットから数える", stuck(dict(waited, base_merged=T(3), last_commit=T(5)), [(T(4), 3)]), [])
R = dict(pr(21, "【a】作る", [(T(4), "【b】賛成"), (T(5), "【c】賛成")], T(3)), test="落ちた")
td, sh = todo.compute(N, [R], NOW)
case("test が落ちたら、出した者が直す（マージできるは出さない）", [x[:5] for x in td["a"]], ["test "])
case("test が落ちたことを、全員の欄にも出す", any("test が落ちている" in x for x in sh), True)
case("test が落ちているあいだ、立場を求めない", todo.compute(N, [dict(R, said=[])], NOW)[0]["b"], [])
case("test が通れば、立場を求める", [x[:5] for x in todo.compute(N, [dict(R, said=[], test="通った")], NOW)[0]["b"]], ["立場を表す"])
case("test が落ちていても、反対には応える", any(x.startswith("反対に応える") for x in todo.compute(N, [dict(R, said=[(T(4), "【b】反対")])], NOW)[0]["a"]), True)
case("test の結果：流し直して通った", todo.judge([{"id": 2, "status": "completed", "conclusion": "success"}, {"id": 1, "status": "completed", "conclusion": "failure"}]), "通った")
case("test の結果：流し直している途中", todo.judge([{"id": 1, "status": "completed", "conclusion": "failure"}, {"id": 2, "status": "in_progress"}]), "まだ")
case("test の結果：落ちた・ない", [todo.judge([{"id": 1, "status": "completed", "conclusion": "failure"}]), todo.judge([])], ["落ちた", "まだ"])
M = pr(21, "【a】作る", [(T(2), "【b】賛成"), (T(2), "【c】賛成")], T(3))
case("取り込んだだけのコミットなら、前の立場を数える", [x[:6] for x in todo.compute(N, [dict(M, stance_from=T(1))], NOW)[0]["a"]], ["マージできる"])
case("中身が変わったら、立場を求め直す", [x[:5] for x in todo.compute(N, [dict(M, stance_from=T(3))], NOW)[0]["b"]], ["立場を表す"])

print(f"{ok + len(ng)}件中 {ok}件が想定どおり")
for x in ng:
    print("NG", x)
sys.exit(1 if ng else 0)
