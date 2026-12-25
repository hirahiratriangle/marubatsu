#!/usr/bin/env python3
"""「やること」の欄だけを見て動いても、制作が途中で止まらないかの確かめ。GitHub は読まない。

  python3 .github/scripts/test_flow.py

欄が「なし」の者はすぐ終わる（憲法第6条1）。だから、欄に出ない役目が一つでもあると、だれも動かずに止まる。
ここでは、10体を「欄に出たことを、そのままするだけ」の者に置き換え、作りたいものを渡してから、受け入れ、
全員の「作業を終えた」までを通しで動かす。だれの欄にも何もないのに終わっていなければ、失敗とする。
"""
import os
import re
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import todo  # noqa: E402

A = ["chousei", "hantai", "jissou", "kaizen", "kiroku", "riyousha", "seika", "shugo", "test", "youken"]
PLAN = [{"filename": "docs/requirements/1-a.md", "status": "added", "patch": "+- A1"}]
APP = [{"filename": "app/a.js", "status": "modified", "patch": "+x"}]
TEST = [{"filename": "tests/a.js", "status": "modified", "patch": "+x"}]
REC = [{"filename": "docs/records/1.md", "status": "added", "patch": "+x"}]


class World:
    def __init__(self, consult=False, iterations=1, against=(), cut=(), fix=False, tests_first=False, long=0, advise=False):
        self.t = datetime(2026, 12, 18, tzinfo=timezone.utc)
        self.items, self.rows, self.log = [], [], []
        self.consult, self.iterations, self.against = consult, iterations, set(against)
        self.cut, self.fix, self.tests_first = set(cut), fix, tests_first
        # long：実装が 10 分で終わらず、この回数だけ途中で区切る。advise：途中の報告に、ほかの者が意見を書く
        self.long, self.advise, self.pieces, self.keys = long, advise, 0, {}
        self.asked, self.accepted, self.starts, self.planned = set(), False, [], 0
        self.read, self.reads = False, 0
        self.goal = self.add("作りたいもの", "目的", pr=False)

    def now(self):
        self.t += timedelta(seconds=5)
        return self.t

    def add(self, title, body="", pr=True, base="develop", files=None):
        t = self.now()
        it = dict(number=len(self.items) + 1, title=title, state="open", pr=pr, base=base if pr else None, body=body, created=t,
                  last_commit=t if pr else None, said=[(t, body)], labels=[], merged=False, files=files, closed_by_human=False, waits=[])
        self.items.append(it)
        return it

    def say(self, it, text):
        it["said"].append((self.now(), text))

    def item(self, line):
        return self.items[int(re.search(r"#(\d+)「", line).group(1)) - 1]

    def close(self, it, merged=False):
        it.update(state="closed", merged=merged)
        for n in re.findall(r"Closes #(\d+)", it["body"]) if merged else []:
            self.items[int(n) - 1]["state"] = "closed"

    def refresh(self):
        import reviewers
        for it in self.items:
            it["waits"] = [n for n in reviewers.bases(it["body"]) if not self.items[n - 1]["merged"]] if it["pr"] else []

    # ---- 欄の 1 行を、そのままする ----
    def act(self, who, line):
        it = self.item(line)
        kind = line.split("：")[0]
        if kind == "立場を表す":
            key = (who, it["number"])
            if who in self.against and it["pr"] and "実装" in it["title"] and key not in self.asked:
                self.asked.add(key)
                return self.say(it, f"【{who}】反対。理由")
            return self.say(it, f"【{who}】賛成")
        if kind == "反対に応える":
            self.say(it, f"【{who}】直した")
            it["last_commit"] = self.now()
        elif kind == "マージできる":
            self.close(it, merged=True)
            for x in self.items:  # develop が進むと、受け入れのPRの最後のコミットも進む
                if x["base"] == "main" and x["state"] == "open":
                    x["last_commit"] = self.now()
            if "計画" in it["title"]:
                self.planned += 1
                if self.planned == 1:
                    self.rows = [{"key": f"A{i + 1}", "iteration": str(i + 1), "state": "未"} for i in range(self.iterations)]
                else:
                    self.rows += [{"key": "A9", "iteration": str(self.iterations + 1), "state": "未"}]
            for r in self.rows:
                if f"（#1 {r['key']}）" in it["title"]:
                    r["state"] = "済"
        elif kind.startswith("計画する"):
            if self.consult and "相談" not in self.asked:
                self.asked.add("相談")
                self.add("【youken】相談：1 要件", "考える点", pr=False)
            elif it is self.goal:
                self.add("【youken】計画のPR（#1）", files=PLAN)
            else:
                self.add(f"【youken】計画のPR：訂正（#1・#{it['number']}）", files=[dict(PLAN[0], status="modified")])
        elif kind.startswith("案を書く"):
            if who in ("hantai", "test"):
                self.say(it, f"【{who}】案：こうする")
        elif kind == "まとめる":
            self.add("【youken】計画のPR（#1）", f"Closes #{it['number']}", files=PLAN)
        elif kind == "反復を始める":
            n = next(r["iteration"] for r in self.rows if r["state"] == "未")
            self.add(f"【youken】反復 {n}：目あて（#1）", pr=False)
        elif kind == "作る":
            key = re.search(r"残り (A\d+)", line).group(1)
            if self.pieces < self.long:
                self.pieces += 1
                self.keys[it["number"]] = line
                return self.say(it, "【jissou】途中：\nしたこと：骨組み\n次：つなぐ\n困りごと：なし\nあと 1 回")
            self.pieces = 0
            self.add(f"【jissou】実装（#1 {key}）", files=TEST if self.tests_first else APP)
        elif kind == "続きをする":
            assert self.reads == 1, f"続きの前に読む往復が {self.reads} 回あった"
            self.act(who, self.keys[it["number"]])
        elif kind == "途中の報告を読む":
            self.read = True
            if self.advise and who == "hantai":
                self.say(it, "【hantai】【宛先：jissou】介入：そこは済んでいる")
        elif kind == "確かめる":
            self.say(it, f"【{who}】確かめ：よい")
        elif kind == "振り返る":
            self.say(it, "【kaizen】振り返り：よい")
        elif kind == "次へ":
            self.close(it)
        elif kind == "受け入れのPRを出す":
            old = [x for x in self.items if x["base"] == "main" and x["state"] == "open"]
            assert not old, "受け入れのPRが 2 本になった"
            self.add("【seika】受け入れ（#1）", "Closes #1", base="main")
        elif kind.startswith("「受け入れ待ち」を付ける"):
            it["labels"] = ["受け入れ待ち"]
        elif kind == "受け入れを止める":
            it["labels"] = []
        elif kind == "受け入れのPRの本文を書き直す":
            it["body"] += "".join(f" Closes #{x['number']}" for x in self.items if x["title"] == "ボタンを上に")
        elif kind == "運用記録を書く":
            self.add("【kiroku】運用記録：#1 まとめ", files=REC)
        elif kind == "作業を終えたと書く":
            self.say(it, f"【{who}】作業を終えた")
        elif kind == "全員の宣言がそろったことを書く":
            self.say(it, "【chousei】10体の宣言がそろった")
            self.accepted = "end"
        elif kind == "応える" or kind == "意見を読む":
            self.say(it, f"【{who}】読んだ")

    def human(self):
        """受け入れ待ちになったら：fix なら一度だけ訂正を渡し、そうでなければ受け入れる"""
        for it in self.items:
            if it["base"] == "main" and it["state"] == "open" and "受け入れ待ち" in it["labels"]:
                if self.fix:
                    self.fix = False
                    self.add("ボタンを上に", "直してほしい", pr=False)
                    return True
                bad = [r["key"] for r in self.rows if r["state"] != "済"] + [x["title"] for x in self.items if x["state"] == "open"
                       and x is not it and x is not self.goal and f"Closes #{x['number']}" not in it["body"]]
                assert not bad, f"直っていないものが受け入れに来た：{bad}"
                self.close(it, merged=True)
                for x in self.items:
                    if not x["pr"] and todo.author_of(x["title"]) is None:
                        x.update(state="closed", closed_by_human=x is self.goal)
                return True
        return False

    def run(self, limit=80):
        for r in range(1, limit + 1):
            self.refresh()
            start = self.now()
            backs = {1: {"rows": self.rows}} if self.rows else {}
            todo.hold(self.items, backs)
            ok = max(self.starts, default=None)
            td, shared = todo.compute(A, self.items, start, ok)
            for n, xs in todo.duties(A, self.items, backs, start, ok).items():
                td[n] = sorted(set(td[n] + xs))
            todo.apply_pauses(td, shared, self.items, self.starts)
            self.read = False
            self.log.append({n: x for n, x in td.items() if x})
            busy = False
            wrote = len(self.items), sum(len(x["said"]) for x in self.items)
            for n in A:
                if r in self.cut and n > "j":  # 上限で、後ろの者が動けないまま途切れた往復
                    continue
                for line in td[n]:
                    if self.item(line)["state"] == "open" or line.startswith(("作業", "運用", "全員")):
                        busy = True
                        self.act(n, line)
            if r not in self.cut:
                self.starts.append(start)
            self.reads = self.reads + 1 if self.read and r not in self.cut else 0 if not self.read and r not in self.cut else self.reads
            # だれも何も書かなかった往復のあとは、続きを待つ報告があるときだけ、次の往復が起きる（agents.yml の --pending）
            quiet = wrote == (len(self.items), sum(len(x["said"]) for x in self.items))
            if quiet and self.read and r not in self.cut and not sum(p[4] <= 1 for p in todo.pauses(self.items, self.starts)):
                return f"{r} 往復目で、途中の報告の続きが起きずに止まった"
            if self.accepted == "end":
                return r
            if not self.human() and not busy and r not in self.cut:
                return f"{r} 往復目で、だれの欄にも何もなく止まった：{[(x['number'], x['title'], x['state'], x['labels']) for x in self.items]}"
        return f"{limit} 往復で終わらない：{self.log[-1]}"


CASES = {
    "ふつうの制作": {}, "要件を相談してから": {"consult": True}, "反復が 3 回": {"iterations": 3},
    "実装に反対が出て直す": {"against": ["hantai", "kaizen"]}, "テストだけのPRから始める": {"tests_first": True},
    "上限で 3 回途切れる": {"cut": [2, 5, 9]}, "受け入れの前に訂正が来る": {"fix": True},
    "長い仕事を 1 回区切る": {"long": 1}, "長い仕事を 4 回区切り、意見も出る": {"long": 4, "advise": True},
    "区切ったあとに上限で途切れる": {"long": 2, "cut": [6, 7, 8]},
    "全部いっしょ": {"consult": True, "iterations": 2, "against": ["test"], "cut": [3, 7], "fix": True, "long": 2, "advise": True},
}
if __name__ == "__main__":
    ng = 0
    for name, k in CASES.items():
        w = World(**k)
        try:
            got = w.run()
        except AssertionError as e:
            got = str(e)
        good = isinstance(got, int)
        ng += not good
        print(("OK " if good else "NG ") + name + "：" + (f"{got} 往復で、終わりの宣言まで進んだ" if good else str(got)))
        if "-v" in sys.argv:
            for i, x in enumerate(w.log, 1):
                print("  ", i, {n: [y[:46] for y in v] for n, v in x.items()})
    print(f"{len(CASES)}件中 {len(CASES) - ng}件が想定どおり")
    sys.exit(1 if ng else 0)
