#!/usr/bin/env python3
"""いまの状態と、エージェントごとのやることを計算して書き出す（.github/workflows/agents.yml が、全員を起こす前に呼ぶ）

  python3 todo.py --repo OWNER/NAME --agents .claude/agents --out <書き出す .md>

LLM は使わない。GitHub の Issue・PR・コメント・レビュー・コミットを読み、決まり（CLAUDE.md・憲法）から
機械で数えられるものだけを数える。エージェントは、まずこれを読み、自分の欄が「なし」なら、ほかに何も読まずに終わる
（2026-12-25 依頼者。前の制作では、欄が「なし」なのに読んで終わった分が使った量の 25% だった）。
だから、決まりで役目が決まっているものは、もれなくここに出す（duties）。中身の判断は書かない。

数えるもの（名前は .claude/agents/ の定義のファイル名）：
- 立場を表す：開いている PR（develop へのPR・受け入れのPR・憲法の改正案）で、見る者（reviewers.py。ふだんは出した者以外の
  全員、テストだけ・受け入れ条件を変えない文書だけのPRは3体）のうち、最後のコミットのあとに
  「【名前】賛成／反対／意見なし」をまだ書いていない者（第6条6・8）。「もとのPR」が入るまでは、だれにも出さない（第6条15）
- マージできる：自分が出した develop へのPRで、見る者が最後のコミットのあとに立場を表し、
  だれの反対もなく、賛成1以上のもの（第6条6）
- 役目（duties）：憲法で受け持ちが決まっていて、その時が来たもの。計画する・反復を始める・作る・確かめる・振り返る・次へ・
  受け入れのPRを出す・「受け入れ待ち」を付ける／外す（第6条8・11・14）、人間の新しいコメントを読む（全員）、
  止まっているもの・進まないPR・同じ条件の 2 本目のPR・PRの上の人間のコメント（chousei。第6条12・13）、停止中の相談（第8条）
- 途中の報告（pauses。第6条18）：10 分で区切った者の「【名前】途中：」。次の往復では、ほかの者に「途中の報告を読む」を出し、
  本人には何も出さない。その次の往復で、本人に「続きをする」を出す。だれも意見を書かなくても続きが始まるよう、
  続きを待っている報告の数を --pending で出す（agents.yml が、動きがなくても次の往復を起こすのに使う）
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
import reviewers  # noqa: E402

# 「【名前】反対への応え」のような返事は、立場と数えない（語のあとが、行の終わり・空白・句読点・かっこ・「です」のときだけ）
STANCE = re.compile(r"\s*【([^】]+)】\s*(賛成|反対|意見なし)(?=$|[\s。．.、,，：:！!（(「]|です|とします|に改め)")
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
ITER_NO = re.compile(r"\s*【youken】\s*反復\s*(\d+)")
ONE_COND = re.compile(r"#(\d+)\s+((?:A\d+[、・\s]*)+)）")
STOP = re.compile(r"停止中|第8条")
PAUSE = re.compile(r"\s*【([a-z]+)】\s*途中[：:]")
NO_REPLY = re.compile(r"返事は(?:要りません|要らない|不要|いりません)")
WAITING = ("受け入れ待ち", "人間への問い", "停止中")
STUCK = 3  # 最後のコミットのあと、この数の往復がたってもマージできなければ「進まないPR」（CLAUDE.md）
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


def stance_from(it):
    """立場を数え始める時刻：最後のコミット。中身が前と完全に同じコミット（取り込んだだけ）なら、その前にさかのぼる（第6条6）"""
    return it.get("stance_from") or it.get("last_commit")


def red(it):
    """必須のチェック「test」が落ちているか"""
    return it["pr"] and it["state"] == "open" and it.get("test") == "落ちた"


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
            others = reviewers_of(names, it)
            # 先に入るべきPRを待つもの・直しを待つもの・test が落ちているものは、まだ立場を求めない
            waits = it.get("waits") or it.get("hold") or red(it)
            st = stances(said, names, stance_from(it))
            if red(it) and who in names:
                todo[who].append(f"test が落ちている：{ref}（先に直す。直したコミットを push すると、test は流れ直す）")
            for n in others:
                if n not in st and not waits:
                    todo[n].append(f"立場を表す：{ref}（{it['base']} へのPR。最後のコミットのあとに、まだ表していない）")
            if who in names and it["base"] != "main" and not waits and all(n in st for n in others):
                if "反対" not in st.values() and "賛成" in st.values():
                    todo[who].append(f"マージできる：{ref}（見る{len(others)}体が立場を表し、反対0・賛成1以上）")
            # 反対した者：出した者がそのあとに説明していれば、取り下げるか続けるかを書く（第6条6）
            for n in (x for x, s in st.items() if s == "反対" and x != who):
                mine = max(t for t, b in said if author_of(b) == n and STANCE.match(b or ""))
                if any(t > mine and author_of(b) == who for t, b in said) and not any(t > mine and author_of(b) == n for t, b in said):
                    todo[n].append(f"反対を取り下げるか続けるかを書く：{ref}（出した者が、反対のあとに書いている）")
            against = sorted(n for n, s in st.items() if s == "反対" and n != who)
            if against and who in names:
                todo[who].append(f"反対に応える：{ref}（反対：{'・'.join(against)}）")
        if it["state"] == "open":
            shared.append(f"開いている{'PR' if it['pr'] else ' Issue'}：{ref}" + ("（人間）" if who is None else f"（{who}）")
                          + "".join(f"［{x}］" for x in it.get("labels", [])) + still(it, said, now)
                          + (f"、もとのPR {'・'.join(f'#{n}' for n in it['waits'])} を待っている" if it.get("waits") else "")
                          + ("、test が落ちている" if red(it) else "")
                          + ("、見るのは3体" if it["pr"] and it["base"] != "main" and len(reviewers_of(names, it)) == reviewers.COUNT else ""))
        # 宛先：書かれたあと、その場所に宛先の者が書いていなければ（開いているものだけ。閉じた場所の相談は終わっている）
        for t, body in (said if it["state"] == "open" else []):
            if NO_REPLY.search(body or ""):  # 「返事は要りません」と書かれたものには、応えなくてよい
                continue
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
            human = [t for t, b in said if author_of(b) is None and t > it["created"]]  # 本文は数えない
            if human:
                shared.append(f"人間の指示：{ref} に人間のコメントが {len(human)} 件（最後は {max(human).astimezone(JST):%m/%d %H:%M}）")
    for n in todo:
        todo[n] = sorted(set(todo[n]))
    return todo, shared


def about(it, num):
    """その Issue・PR が #num に触れているか。相談の Issue の題は「相談：25 …」で、番号に # が付かない"""
    return any(re.search(rf"(?:#|相談：\s*#?){num}(?!\d)", x or "") for x in (it["title"], it.get("body")))


def hold(items, backs):
    """受け入れのPRを、まだ見る時でないものにする（it["hold"]）。訂正や追加を直しているあいだは、立場を求めず、
    「受け入れ待ち」も付けない（第6条11）。直している途中のものを、人間が受け入れてしまわないため。
    直している途中＝「未」の条件・開いている反復・開いている develop へのPR・まだ取り込まれていない人間の Issue がある"""
    opened = [it for it in items if it["state"] == "open"]
    goals = [it for it in opened if not it["pr"] and author_of(it["title"]) is None]
    for acc in (it for it in opened if it["pr"] and it["base"] == "main" and author_of(it["title"]) == "seika"):
        acc["hold"] = any(r["state"] != "済" for g in goals for r in (backs.get(g["number"]) or {}).get("rows") or []) \
            or any(not it["pr"] and ITERATION.match(it["title"]) for it in opened) \
            or any(it["pr"] and it["base"] != "main" and author_of(it["title"]) for it in opened) \
            or any(g["created"] > acc["created"] and not any(it["pr"] and it.get("merged") and about(it, g["number"]) for it in items) for g in goals)


def reviewers_of(names, it):
    """そのPRに立場を表す者（reviewers.py）。main へのPR（受け入れ・憲法の改正案）は、いつも出した者以外の全員"""
    who = author_of(it["title"])
    files = it.get("files") if it["base"] != "main" else None
    return reviewers.reviewers(names, who, files, [b for _, b in it["said"]])


def duties(names, items, backs, now, ok_round=None, rounds=()):
    """憲法で受け持ちが決まっていて、その時が来た役目。{名前: [やること]}
    ok_round：上限などで途切れずに終わった、いちばん新しい往復の始まり（人間の新しいコメントを、まだだれも読めていないかを見る）
    rounds：途切れずに終わった起動の [(起動の始まり, 往復の数)]（進まないPRを数える）"""
    out = {n: [] for n in names}

    def give(n, text):
        if n in out:
            out[n].append(text)

    ref = lambda it: f"#{it['number']}「{it['title']}」"  # noqa: E731
    by = lambda it: author_of(it["title"])  # noqa: E731
    opened = [it for it in items if it["state"] == "open"]
    prs = [it for it in opened if it["pr"]]
    asks = [it for it in opened if not it["pr"] and CONSULT.match(it["title"])]
    goals = [it for it in opened if not it["pr"] and by(it) is None]
    accept = [it for it in prs if it["base"] == "main" and by(it) == "seika"]
    busy = lambda who, num: any(by(it) == who and about(it, num) for it in prs + asks)  # noqa: E731

    for g in goals:
        num = g["number"]
        rows = (backs.get(num) or {}).get("rows") or []
        if not rows:
            # 計画の前（要件のPRがまだない）。受け入れのPRへの訂正など、すでにだれかが取り込んだものは出さない
            if not any(about(it, num) and by(it) in names and (it["state"] == "open" or it.get("merged")) for it in items if it["pr"]) \
                    and not busy("youken", num):
                give("youken", f"計画する：{ref(g)}（要件とバックログがまだない。第6条14）")
        else:
            iters = [it for it in opened if not it["pr"] and ITERATION.match(it["title"]) and about(it, num)]
            left = [r["key"] for r in rows if r["state"] != "済"]
            for it in iters:
                m = ITER_NO.match(it["title"])
                mine = [r for r in rows if m and r["iteration"] == m.group(1)] or rows
                todo_now = [r["key"] for r in mine if r["state"] != "済"]
                done = {c.group(1) for _, b in it["said"] for c in [CHECKED.match(b or "")] if c}
                if todo_now:
                    if not busy("jissou", num):
                        give("jissou", f"作る：{ref(it)}（残り {'・'.join(todo_now)}。第6条14）")
                elif any(n not in done for n in CHECKERS):
                    if not busy("jissou", num):
                        for n in CHECKERS:
                            if n not in done:
                                give(n, f"確かめる：{ref(it)}（選ばれた条件がすべて develop に入った。第6条14）")
                elif not any(REVIEWED.match(b or "") for _, b in it["said"]):
                    give("kaizen", f"振り返る：{ref(it)}（三つの確かめがそろった。第6条14）")
                elif not busy("youken", num):
                    give("youken", f"次へ：{ref(it)}（振り返りが書かれた。第6条14）")
            if not iters:
                if left and not busy("youken", num):
                    give("youken", f"反復を始める：{ref(g)}（残り {'・'.join(left)}。開いている反復がない。第6条14）")
                elif not left and not accept and not any(by(it) in names and it["base"] != "main" for it in prs) and not asks:
                    give("seika", f"受け入れのPRを出す：{ref(g)}（条件がすべて済み、開いている反復もPRもない。第6条8）")
        # 人間の新しいコメント：途切れずに終わった往復の始まりより後のものは、まだ読んでいない者がいる
        new = [t for t, b in g["said"] if t and t > g["created"] and author_of(b) is None and (ok_round is None or t > ok_round)]
        if new:
            for n in names:
                give(n, f"人間の新しいコメントを読む：{ref(g)}（{max(new).astimezone(JST):%m/%d %H:%M}。第6条12）")
        for it in accept:
            if g["created"] > it["created"] and "受け入れ待ち" in it.get("labels", []):
                if it.get("hold"):
                    give("seika", f"受け入れを止める：{ref(it)}（人間が {ref(g)} を渡した。第6条11）")
            if g["created"] > it["created"] and not it.get("hold") \
                    and not re.search(rf"(?i)closes[^\n]*#{g['number']}(?!\d)", it.get("body") or ""):
                give("seika", f"受け入れのPRの本文を書き直す：{ref(it)}（{ref(g)} が済んだ。Closes に足す。第6条11）")
    for it in accept:
        if it.get("hold"):
            continue
        st = stances(it["said"], names, stance_from(it))
        if not red(it) and "受け入れ待ち" not in it.get("labels", []) and all(n in st for n in names if n != "seika") \
                and "反対" not in st.values() and "賛成" in st.values():
            give("seika", f"「受け入れ待ち」を付ける：{ref(it)}（全員が立場を表し、反対0・賛成1以上。第6条8）")

    # 調整役：動いていないもの・進まないPR・同じ条件の 2 本目のPR・PRの上の人間のコメント
    titles = [it["title"] for it in items]
    for it in opened:
        if by(it) is None:
            continue
        said = sorted((x for x in it["said"] if x[0]), key=lambda x: x[0])
        if still(it, said, now) and said and author_of(said[-1][1]) != "chousei" and not set(WAITING) & set(it.get("labels", [])):
            give("chousei", f"動いていないことを一度だけ書く：{ref(it)}{still(it, said, now)}")
        if "停止中" in it.get("labels", []):
            stop = max((t for t, b in said if STOP.search(b or "")), default=it["created"])
            for n in names:
                if not any(t >= stop and author_of(b) == n for t, b in said):
                    give(n, f"停止中の相談：{ref(it)}（再開するかを相談して決める。第8条）")
        if not it["pr"]:
            continue
        human = [t for t, b in said if t > it["created"] and author_of(b) is None and b.strip()]
        if human and not any(t > max(human) and author_of(b) == "chousei" for t, b in said):
            give("chousei", f"Issue で渡してほしいと書く：{ref(it)}（PRの上に人間のコメントがある。第6条12）")
        if it["base"] == "main":
            continue
        # 往復は、最後のコミットと、最後の「もとのPR」がマージされた時刻の、遅いほうのあとだけを数える（待っていた間は数えない）
        last = max((t for t in (it.get("last_commit"), it.get("base_merged")) if t), default=None)
        n = sum(k for t, k in rounds if last and t > last)
        st = stances(said, names, stance_from(it))
        ready = all(x in st for x in reviewers_of(names, it)) and "反対" not in st.values() and "賛成" in st.values()
        if n >= STUCK and not ready and not it.get("waits") and not any(re.search(rf"進まないPR：\s*#{it['number']}(?!\d)", x) for x in titles):
            give("chousei", f"進まないPRをIssueに書き出す：{ref(it)}（最後のコミットか、もとのPRのマージのあと {n} 往復）")
        m = ONE_COND.search(it["title"])
        for key in re.findall(r"A\d+", m.group(2)) if m and by(it) == "jissou" else []:
            same = [x["number"] for x in items if x["pr"] and x["number"] < it["number"] and by(x) == "jissou" and x.get("merged")
                    for c in [ONE_COND.search(x["title"])] if c and c.group(1) == m.group(1) and key in re.findall(r"A\d+", c.group(2))]
            if same and not any(author_of(b) == "chousei" and "同じ条件" in (b or "") for _, b in said):
                give("chousei", f"同じ条件のPRが続いていることを書く：#{m.group(1)} {key}（{'・'.join(f'#{x}' for x in same)} のあとに #{it['number']}。"
                     "先に確かめ方を要件で決め直す。第6条15）")
    return out


def pauses(items, starts):
    """続きを待っている途中の報告。[(名前, Issue・PR, 時刻, 文, そのあとに途切れずに始まった往復の数, 続いた回数)]
    starts：途切れなかった往復の始まりの並び。報告のあとに、本人が何かを書くか出すかしていれば、続きは始まっている"""
    out = []
    for n in sorted({m.group(1) for it in items for _, b in it["said"] for m in [PAUSE.match(b or "")] if m}):
        mine = sorted(((t, b, it) for it in items for t, b in it["said"] if t and author_of(b) == n), key=lambda x: x[0])
        t, body, it = mine[-1]
        if not PAUSE.match(body) or it["state"] != "open":
            continue
        if any(author_of(x["title"]) == n and any(y and y > t for y in (x["created"], x.get("last_commit"))) for x in items):
            continue
        run = 0
        for _, b, _ in reversed(mine):
            if not PAUSE.match(b):
                break
            run += 1
        out.append((n, it, t, body, sum(s > t for s in starts), run))
    return out


def apply_pauses(todo, shared, items, starts):
    """途中の報告を、欄に出す（第6条18）"""
    for n, it, t, body, after, run in pauses(items, starts):
        ref = f"#{it['number']}「{it['title']}」"
        if after == 0:
            text = re.sub(r"\s*\n\s*", " ／ ", body.strip())[:700]
            shared.append(f"途中の報告：{ref} {t.astimezone(JST):%H:%M}　{text}")
            for x in todo:
                if x != n:
                    todo[x] = todo[x] + [f"途中の報告を読む：{ref} の {n}（文は「全員」の欄にある。介入が要るときだけ書く。第6条18）"]
            todo[n] = []  # 本人は、ほかの者が読む往復を 1 回待つ
            if run >= 3 and "chousei" in todo and n != "chousei":
                todo["chousei"] = todo["chousei"] + [f"仕事を分けるかを問う：{ref} の {n}（途中の報告が {run} 回続いている。第6条18）"]
        elif n in todo:
            m = sum(1 for t2, b in it["said"] if t2 and t2 > t and author_of(b) != n)
            todo[n] = [f"続きをする：{ref}（{t.astimezone(JST):%H:%M} の途中の報告の続き。そのあとの書き込み {m} 件を先に読む。第6条18）"] \
                + [x for x in todo[n] if f"#{it['number']}「" not in x or x.startswith(("応える", "立場", "反対"))]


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


def rounds_of(records):
    """起動の記録（wakes/）から、([(起動の始まり, 往復の数)]（途切れずに終わった起動だけ）, [途切れなかった往復の始まり])。
    往復ごとの始まりを残していない前の記録は、最後の往復の始まりだけを使う"""
    rows, starts, began = [], [], {}
    d = os.path.join(records or "", "wakes")
    for f in sorted(os.listdir(d))[-DAYS:] if records and os.path.isdir(d) else []:
        for line in open(os.path.join(d, f), encoding="utf-8"):
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(rec, dict):
                continue
            if rec.get("phase") == "start":
                began[rec.get("run_id")] = when(rec.get("time"))
            if rec.get("phase") != "end":
                continue
            mine = [t for t in map(when, rec.get("round_starts") or [rec.get("last_round_start")]) if t]
            if rec.get("errors") or str(rec.get("exit", "0")) != "0":
                mine = mine[:-1]  # 途切れたのは最後の往復
            elif began.get(rec.get("run_id")):
                rows.append((began[rec["run_id"]], int(rec.get("rounds") or 0)))
            starts += mine
    return rows, starts


def settled(repo, it, commits):
    """stance_from の時刻。最後のコミットより前の立場があるときだけ調べる。確かめられなければ、最後のコミットのまま"""
    last = it["last_commit"]
    if not commits or any(d is None for d, _ in commits) \
            or not any(t and t <= last and STANCE.match(b or "") for t, b in it["said"]):
        return last
    try:
        return reviewers.same_since(commits, reviewers.same_by(it["base"], lambda p: gh(f"repos/{repo}/{p}")))
    except Exception as e:
        print(f"::warning::#{it['number']} の中身を比べられなかった（{str(e)[:200]}）", file=sys.stderr)
        return last


def test_of(repo, sha):
    """必須のチェック「test」の、いちばん新しい結果：落ちた・通った・まだ（流れている・分からない）"""
    try:
        runs = gh(f"repos/{repo}/commits/{sha}/check-runs?check_name=test&per_page=100").get("check_runs") or []
    except Exception as e:
        print(f"::warning::test の結果を読めなかった（{str(e)[:200]}）", file=sys.stderr)
        return "まだ"
    return judge(runs)


def judge(runs):
    last = max(runs, key=lambda r: r.get("id") or 0, default={})
    if last.get("status") != "completed":
        return "まだ"
    return "落ちた" if last.get("conclusion") in ("failure", "timed_out", "cancelled", "startup_failure") else "通った"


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
              "merged": bool((r.get("pull_request") or {}).get("merged_at")), "body": r.get("body") or ""}
        # 本文も、出した時刻に書いたものとして数える（宛先など）
        it["said"].append((when(r["created_at"]), r.get("body") or ""))
        if it["pr"] and r["state"] == "open":
            pr = gh(f"repos/{repo}/pulls/{num}")
            it["base"] = pr["base"]["ref"]
            it["files"] = reviewers.files_of(repo, num) if it["base"] != "main" else None
            it["waits"], merged = reviewers.base_states(repo, it["body"])
            it["base_merged"] = when(merged)
            for rv in gh_list(f"repos/{repo}/pulls/{num}/reviews", 2):
                it["said"].append((when(rv.get("submitted_at")), rv.get("body") or ""))
            commits = gh_list(f"repos/{repo}/pulls/{num}/commits", 3)
            dates = [when(c["commit"]["committer"]["date"]) for c in commits]
            it["last_commit"] = max(d for d in dates if d) if any(dates) else None
            it["stance_from"] = settled(repo, it, [(d, c["sha"]) for d, c in zip(dates, commits)])
            it["test"] = test_of(repo, pr["head"]["sha"])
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
    ap.add_argument("--out", default="")
    ap.add_argument("--prev-round-start", default="", help="この起動の中で、すでに終わった往復の始まり（UTC、ISO 形式、「,」区切り。最初の往復なら空）")
    ap.add_argument("--pending", action="store_true", help="続きを待っている途中の報告の数だけを出す（0 なら、ない）")
    ap.add_argument("--records", default="", help="records ブランチの作業場所（起動の記録を読む）")
    a = ap.parse_args()
    names = sorted(f[:-3] for f in os.listdir(a.agents) if f.endswith(".md"))
    now = datetime.now(timezone.utc)
    if a.pending:
        # 報告のあとの往復がまだ 1 回以下なら、読む往復か続きの往復が要る。確かめられなければ 0（ふつうの判断に任せる）
        try:
            starts = rounds_of(a.records)[1] + [t for t in map(when, a.prev_round_start.split(",")) if t]
            print(sum(p[4] <= 1 for p in pauses(fetch(a.repo, now), starts)))
        except Exception as e:
            print(f"::warning::途中の報告を確かめられなかった（{str(e)[:200]}）", file=sys.stderr)
            print(0)
        return
    try:
        items = fetch(a.repo, now)
        rounds, starts = rounds_of(a.records)
        # この起動の中で終わった往復は、途切れていない（途切れたら続けない）
        starts += [t for t in map(when, a.prev_round_start.split(",")) if t]
        ok = max(starts, default=None)
        backs = fetch_backlog(a.repo)
        hold(items, backs)
        todo, shared = compute(names, items, now, ok)
        # 役目は、もれると早く終わりすぎる。計算できなければ、全体を「計算できなかった」にして、いつもどおり読ませる
        for n, xs in duties(names, items, backs, now, ok, rounds).items():
            todo[n] = sorted(set(todo[n] + xs))
        apply_pauses(todo, shared, items, starts)
        shared += progress(items, backs)
        text = render(names, todo, shared, now)
    except Exception as e:  # 確かめられなくても、起こすのは止めない
        text = render(names, {}, [], now, error=str(e)[:300])
    with open(a.out, "w", encoding="utf-8") as f:
        f.write(text)
    print(text)


if __name__ == "__main__":
    sys.exit(main())
