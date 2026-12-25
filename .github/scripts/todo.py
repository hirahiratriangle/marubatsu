#!/usr/bin/env python3
"""いまの状態と、エージェントごとのやることを計算して書き出す（.github/workflows/agents.yml が、全員を起こす前に呼ぶ）

  python3 todo.py --repo OWNER/NAME --agents .claude/agents --out <書き出す .md>

LLM は使わない。GitHub の Issue・PR・コメント・レビュー・コミットを読み、決まり（CLAUDE.md・憲法）から
機械で数えられるものだけを数える。エージェントは、まずこれを読み、自分の欄が空で、開いているものもなければ、
GitHub を読みに行かずに終わる（読む量を減らし、トークンを節約する。2026-12-18 依頼者）。
ここに出ないことでも、自分の役割でやることがあると判断したら動いてよい（このまとめは手がかりで、決まりではない）。

数えるもの（名前は .claude/agents/ の定義のファイル名）：
- 立場を表す：開いている PR（develop へのPR・受け入れのPR・憲法の改正案）で、出した者以外のうち、
  最後のコミットのあとに「【名前】賛成／反対／意見なし」をまだ書いていない者（第6条6・8）
- マージできる：自分が出した develop へのPRで、出した者以外の全員が最後のコミットのあとに立場を表し、
  反対0・賛成1以上のもの（第6条6）
- 応える：開いている Issue・PR の【宛先：名前】のあるコメントで、その場所に名前の者がそのあと書いていないもの（第6条7）
- 意見を読む：自分が出した Issue・PR に、自分が最後に書いたあと、ほかの者や人間が書いたもの（第6条7）
- 作業を終えたと書く：人間が立てて閉じた Issue（作りたいもの）に、まだ「【名前】作業を終えた」がない者。
  全員がそろったら、chousei がそろったことを書く（第6条10）。
  kiroku には、先に運用記録を書くことを出し、そのPRがマージされてから出す（第13条）
- 止まっているもの（全員の欄に事実だけ）：開いている Issue・PR のラベルと、最後の書き込みから 1 日以上たったもの
- 人間の指示：開いている人間の Issue と、そこへの人間のコメント（第6条12）
- バックログと反復（全員の欄に事実だけ）：develop のバックログの「済」の数・残りの条件・古いままの条件、
  開いている反復の Issue に、確かめと振り返りを誰が書いたか（第6条14・15）。次に誰が何をするかは書かない
- 考える工程の相談（第6条17）：開いている「【担当】相談：…」の Issue に、誰が「【名前】案：」を書いたか（全員の欄に事実だけ）。
  問いを立てたあとに始まった往復がまだ終わっていなければ、担当以外でまだ書いていない者に「案を書く（言うことがあれば）」を出す。
  終わっていれば、担当に「まとめる」を出す。往復が終わったかは、前の往復の始まりの時刻（--prev-round-start）で見る。
  案の中身は読まない・数で何も決めない
確かめられなかったときは、その旨を書き、エージェントはいつもどおり GitHub を読む（止まるより続ける）。
"""
import argparse
import base64
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import backlog  # noqa: E402

STANCE = re.compile(r"\s*【([^】]+)】\s*(賛成|反対|意見なし)")
NAMED = re.compile(r"\s*【([a-z]+)】")
TO = re.compile(r"【宛先：([a-z]+)】")
DONE = re.compile(r"\s*【([a-z]+)】\s*作業を終えた")
ITERATION = re.compile(r"\s*【youken】\s*反復")
CHECKED = re.compile(r"\s*【([a-z]+)】\s*確かめ")
REVIEWED = re.compile(r"\s*【kaizen】\s*振り返り")
CHECKERS = ("test", "riyousha", "seika")
RECORD = re.compile(r"\s*【kiroku】\s*運用記録：\s*#(\d+)(?!\d)")
CONSULT = re.compile(r"\s*【([a-z]+)】\s*相談：")
PROPOSAL = re.compile(r"\s*【([a-z]+)】\s*案：")
DAYS = 14
JST = timezone(timedelta(hours=9))


def gh(path):
    out = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip())
    return json.loads(out.stdout or "[]")


def gh_list(path, pages=5):
    rows = []
    sep = "&" if "?" in path else "?"
    for p in range(1, pages + 1):
        got = gh(f"{path}{sep}per_page=100&page={p}")
        rows += got
        if len(got) < 100:
            break
    return rows


def when(text):
    try:
        return datetime.fromisoformat((text or "").replace("Z", "+00:00"))
    except ValueError:
        return None


def author_of(title_or_body):
    """名乗り（【名前】）があればその名前。【宛先：…】から始まるもの（名乗りを書き忘れたエージェント）は "?"。
    【 から始まらないものは None（人間が書いたもの。名乗りがないのが人間のしるし）。"""
    text = (title_or_body or "").lstrip()
    m = NAMED.match(text)
    if m:
        return m.group(1)
    return "?" if text.startswith("【") else None


def stances(said, names, last_commit):
    """最後のコミットのあとの、名前ごとの最後の立場。said は (日時, 本文) の並び。"""
    out = {}
    for t, body in sorted((x for x in said if x[0]), key=lambda x: x[0]):
        m = STANCE.match(body or "")
        if m and m.group(1) in names and (last_commit is None or t > last_commit):
            out[m.group(1)] = m.group(2)
    return out


def still(it, said, now):
    """最後の書き込みから 1 日以上たっていれば、その日数。"""
    last = max([t for t, _ in said] + [t for t in (it.get("created"), it.get("last_commit")) if t], default=None)
    days = (now - last).days if last else 0
    return f"、最後の書き込みから {days} 日" if days >= 1 else ""


def consults(names, items, todo, shared, prev_round):
    """考える工程の相談（第6条17）。prev_round は前の往復が始まった時刻（なければ None）。
    問いのあとに前の往復が始まっていれば、その往復は今の往復の前に終わっているので、案を書く往復は済んでいる"""
    for it in items:
        m = CONSULT.match(it["title"]) if not it["pr"] and it["state"] == "open" else None
        if not m:
            continue
        owner, asked = m.group(1), it.get("created")
        ref = f"#{it['number']}「{it['title']}」"
        wrote = sorted({p.group(1) for _, b in it["said"] for p in [PROPOSAL.match(b or "")] if p and p.group(1) in names})
        passed = bool(prev_round and asked and prev_round > asked)
        # まとめのPR（本文に Closes #番号）がもう出ていれば、まとめるは出さない
        closes = re.compile(rf"(?i)\bcloses\s+#{it['number']}(?!\d)")
        summary = [p["number"] for p in items if p["pr"] and p["state"] == "open" and any(closes.search(b or "") for _, b in p["said"])]
        shared.append(f"相談 {ref}：担当 {owner}、案を書いた {'・'.join(wrote) or 'なし'}、"
                      + ("案を書く往復は済んだ" if passed else "案を書く往復の途中")
                      + (f"、まとめのPR {'・'.join(f'#{n}' for n in summary)}" if summary else ""))
        if summary:
            continue
        if passed:
            if owner in todo:
                todo[owner].append(f"まとめる：{ref}（問いのあとの往復が終わった。案を書いた {'・'.join(wrote) or 'なし'}）")
        else:
            for n in names:
                if n != owner and n not in wrote:
                    todo[n].append(f"案を書く（言うことがあれば一度）：{ref}（書く前に、ほかの者の案を読まない）")


def compute(names, items, now, prev_round=None):
    """items：Issue・PR ごとの辞書（number・title・state・pr・base・closed_by_human・said（(日時, 本文) の並び）・last_commit）。
    prev_round：前の往復が始まった時刻（相談の往復が済んだかを見る）。
    戻り値：{名前: [やること]}・全員向けの欄（[行]）"""
    todo = {n: [] for n in names}
    shared = []
    consults(names, items, todo, shared, prev_round)
    # 運用記録のPR：{作りたいものの番号: 開いているか・マージされたか}。マージされずに閉じたものは、ないものとみなす
    records = {}
    for it in items:
        m = RECORD.match(it["title"]) if it["pr"] else None
        if m and (it.get("merged") or it["state"] == "open"):
            num = int(m.group(1))
            records[num] = "merged" if it.get("merged") or records.get(num) == "merged" else "open"
    for it in items:
        num, title = it["number"], it["title"]
        who = author_of(title)
        said = [(t, b) for t, b in it["said"] if t]
        ref = f"#{num}「{title}」"
        if it["pr"] and it["state"] == "open":
            others = [n for n in names if n != who]
            st = stances(said, names, it.get("last_commit"))
            for n in others:
                if n not in st:
                    todo[n].append(f"立場を表す：{ref}（{it['base']} へのPR。最後のコミットのあとに、まだ表していない）")
            if who in names and it["base"] != "main" and all(n in st for n in others):
                if "反対" not in st.values() and "賛成" in st.values():
                    todo[who].append(f"マージできる：{ref}（全員が立場を表し、反対0・賛成1以上）")
            against = sorted(n for n, s in st.items() if s == "反対")
            if against and who in names:
                todo[who].append(f"反対に応える：{ref}（反対：{'・'.join(against)}）")
        if it["state"] == "open":
            shared.append(f"開いている{'PR' if it['pr'] else ' Issue'}：{ref}" + ("（人間）" if who is None else f"（{who}）")
                          + "".join(f"［{x}］" for x in it.get("labels", [])) + still(it, said, now))
        # 宛先：書かれたあと、その場所に宛先の者が書いていなければ（開いているものだけ。閉じた場所の相談は終わっている）
        for t, body in (said if it["state"] == "open" else []):
            for n in set(TO.findall(body or "")):
                if n in todo and not any(t2 > t and author_of(b2) == n for t2, b2 in said):
                    todo[n].append(f"応える：{ref}（{t.astimezone(JST):%m/%d %H:%M} の【宛先：{n}】）")
        # 自分が出したものへの、自分が最後に書いたあとの意見
        if who in names and it["state"] == "open":
            mine = [t for t, b in said if author_of(b) == who]
            last_mine = max(mine) if mine else it.get("created")
            # 立場（賛成・反対・意見なし）は「立場」「反対に応える」で数えるので、ここでは数えない
            newer = [(t, b) for t, b in said if last_mine and t > last_mine and author_of(b) != who and not STANCE.match(b or "")]
            if newer:
                todo[who].append(f"意見を読む：{ref}（自分が最後に書いたあとに {len(newer)} 件）")
        # 人間の作りたいもの（Issue）が閉じたら、作業を終えたと書く
        if not it["pr"] and who is None and it["state"] == "closed" and it.get("closed_by_human"):
            done = {DONE.match(b).group(1) for t, b in said if DONE.match(b or "")}
            for n in names:
                if n == "kiroku" and n not in done and records.get(num) != "merged":
                    if num not in records:
                        todo[n].append(f"運用記録を書く：{ref}（人間が閉じた。PRの題は「【kiroku】運用記録：#{num} …」）")
                elif n not in done:
                    todo[n].append(f"作業を終えたと書く：{ref}（人間が閉じた。まだ書いていない）")
            if "chousei" in todo and set(names) <= done:
                last_done = max(t for t, b in said if DONE.match(b or ""))
                if not any(t > last_done and author_of(b) == "chousei" for t, b in said):
                    todo["chousei"].append(f"全員の宣言がそろったことを書く：{ref}（{len(names)}体が作業を終えたと書いた）")
        # 開いている人間の Issue への人間のコメント（指示）
        if not it["pr"] and who is None and it["state"] == "open":
            human = [t for t, b in said if author_of(b) is None]
            if human:
                shared.append(f"人間の指示：{ref} に人間のコメントが {len(human)} 件（最後は {max(human).astimezone(JST):%m/%d %H:%M}）")
    for n in todo:
        todo[n] = sorted(set(todo[n]))
    return todo, shared


def progress(items, backs):
    """バックログと反復の、いまの事実（全員の欄の行）。backs は backlog.check の結果"""
    lines = []
    titles = {it["number"]: it for it in items}
    for num, r in backs.items():
        it = titles.get(num)
        # 閉じた作りたいものは、古いままのところがあるときだけ出す
        if not r["rows"] or (not r["problems"] and (it is None or it["state"] != "open")):
            continue
        left = [x["key"] for x in r["rows"] if x["state"] != "済"]
        line = f"バックログ #{num}：済 {len(r['rows']) - len(left)}/{len(r['rows'])}"
        if left:
            line += f"、残り {'・'.join(left)}"
        if r["stale"]:
            line += f"、古いまま {'・'.join(r['stale'])}"
        if len(r["problems"]) > len(r["stale"]):
            line += f"、ほかの食い違い {len(r['problems']) - len(r['stale'])} 件"
        lines.append(line)
    for it in items:
        if it["pr"] or it["state"] != "open" or not ITERATION.match(it["title"]):
            continue
        done = {m.group(1) for _, b in it["said"] for m in [CHECKED.match(b or "")] if m}
        yes = [n for n in CHECKERS if n in done]
        review = "済" if any(REVIEWED.match(b or "") for _, b in it["said"]) else "まだ"
        lines.append(f"反復 #{it['number']}：確かめを書いた {'・'.join(yes) or 'なし'}、振り返り {review}")
    return lines


def fetch_backlog(repo):
    """develop の要件とバックログを読んで、食い違いを数える。まだなければ空"""
    def read(d, pattern):
        try:
            files = gh(f"repos/{repo}/contents/{d}?ref=develop")
        except RuntimeError as e:
            if "404" in str(e):
                return {}
            raise
        out = {}
        for f in files:
            m = pattern.fullmatch(f["name"])
            if m:
                text = base64.b64decode(gh(f"repos/{repo}/contents/{d}/{f['name']}?ref=develop")["content"]).decode("utf-8")
                out[int(m.group(1))] = out.get(int(m.group(1)), "") + text + "\n"
        return out
    backs = read("docs/backlog", backlog.BACK)
    return backlog.check(read("docs/requirements", backlog.REQ), backs) if backs else {}


def fetch(repo, now):
    since = (now - timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows = gh_list(f"repos/{repo}/issues?state=all&sort=updated&direction=desc&since={since}")
    comments = gh_list(f"repos/{repo}/issues/comments?sort=created&direction=desc&since={since}")
    by_issue = {}
    for c in comments:
        num = int(c["issue_url"].rsplit("/", 1)[1])
        by_issue.setdefault(num, []).append((when(c["created_at"]), c.get("body") or ""))
    items = []
    for r in rows:
        num = r["number"]
        it = {"number": num, "title": r["title"], "state": r["state"], "pr": "pull_request" in r,
              "created": when(r["created_at"]), "closed": when(r.get("closed_at")), "said": list(by_issue.get(num, [])), "base": None, "last_commit": None,
              "closed_by_human": False, "labels": [x["name"] for x in r.get("labels", [])],
              "merged": bool((r.get("pull_request") or {}).get("merged_at"))}
        # 本文も、出した時刻に書いたものとして数える（宛先など）
        it["said"].append((when(r["created_at"]), r.get("body") or ""))
        if it["pr"] and r["state"] == "open":
            pr = gh(f"repos/{repo}/pulls/{num}")
            it["base"] = pr["base"]["ref"]
            for rv in gh_list(f"repos/{repo}/pulls/{num}/reviews", 2):
                it["said"].append((when(rv.get("submitted_at")), rv.get("body") or ""))
            commits = gh_list(f"repos/{repo}/pulls/{num}/commits", 3)
            dates = [when(c["commit"]["committer"]["date"]) for c in commits]
            it["last_commit"] = max(d for d in dates if d) if any(dates) else None
        if not it["pr"] and r["state"] == "closed" and author_of(r["title"]) is None:
            # 人間が閉じた（受け入れた）作りたいもの：閉じた人が持ち主か（エージェントも同じアカウントなので、
            # main へのPRのマージで閉じたもの＝state_reason が completed のものを受け入れとみなす）
            it["closed_by_human"] = r.get("state_reason") == "completed"
        items.append(it)
    return items


def render(names, todo, shared, now, error=None):
    lines = [f"# いまの状態とやること（{now.astimezone(JST):%Y-%m-%d %H:%M} 日本時間。起こす仕組みが計算したもの）", ""]
    if error:
        lines += [f"計算できなかった：{error}", "いつもどおり GitHub を読んで確かめてください。", ""]
        return "\n".join(lines) + "\n"
    lines += ["## 全員", ""]
    lines += [f"- {s}" for s in shared] or ["- 開いている Issue・PR はない"]
    lines.append("")
    for n in names:
        lines += [f"## {n}", ""]
        lines += [f"- {t}" for t in todo[n]] or ["- なし"]
        lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--agents", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--prev-round-start", default="", help="前の往復が始まった時刻（UTC、ISO 形式）")
    a = ap.parse_args()
    names = sorted(f[:-3] for f in os.listdir(a.agents) if f.endswith(".md"))
    now = datetime.now(timezone.utc)
    try:
        items = fetch(a.repo, now)
        todo, shared = compute(names, items, now, when(a.prev_round_start))
        try:
            shared += progress(items, fetch_backlog(a.repo))
        except Exception as e:  # バックログが読めなくても、ほかのまとめは渡す
            shared.append(f"バックログは計算できなかった：{str(e)[:200]}")
        text = render(names, todo, shared, now)
    except Exception as e:  # 確かめられなくても、起こすのは止めない
        text = render(names, {}, [], now, error=str(e)[:300])
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    sys.exit(main())
