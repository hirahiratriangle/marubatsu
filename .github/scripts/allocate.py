#!/usr/bin/env python3
"""10体それぞれを、どのモデル・どの考える深さで起こすかを、数値最適化で決める（憲法第6条16）

  allocate.py show                              割り当てと、使った量の表を出す（エージェントも動かしてよい。読むだけ）
  allocate.py report [--goal 番号]              制作ごとに、誰が、どのモデルで、どれだけ活動したかの表を出す（同じく、読むだけ）
  allocate.py check                             docs/backlog/models.md の書き方を確かめる（test.yml が流す）
  allocate.py record --records DIR --transcripts DIR --run-id ID --repo OWNER/NAME
                                                この起動で使った量を usage/〈日本時間の日付〉.jsonl に残す（agents.yml）
  allocate.py apply --records DIR --models FILE --agents DIR
                                                割り当てを計算し、作業場所の定義の model・effort を書き換える（agents.yml）
  allocate.py rebuild --records DIR --runs DIR --repo OWNER/NAME
                                                残してある会話の記録（非公開の置き場の runs/）から、usage/ を作り直す（人間が手で動かす）

usage/ の 1 行は、1 回の起動の、エージェント・モデル・深さごとの合計：
  goal・goal_title その起動のときに続いていた制作（人間の作りたいものの Issue）の番号と題。制作の外なら null・
  runs 起きた回数（往復ごとに 1 回）・minutes 動いた時間（分）・tools 道具を使った回数・
  writes GitHub への書き込み（gh で Issue・PR を作る、コメントする、レビューする、マージするなどのコマンドの数）・
  output 書いたトークン・points 使った量（点）・
  active この起動で、部隊が実際に動いていた時間（分）。1 体でも動いていた時間を、重なりを除いて数える。
  利用上限などのエラーで止まっていた間は入れない。起動ごとの値で、その起動のどの行にも同じ値を書く

受け持ちを分ける。LLM は使わない。
- 何が大事か（重み）：部隊が相談して docs/backlog/models.md に書く
- 使ってよい量（枠）：人間が変数 AGENTS_BUDGET で決める（1 往復あたりの点。環境変数 AGENTORG_BUDGET で渡る）
- どう配るか：この道具が、枠の中で「重み × 組の良さ」の合計がいちばん大きい組み合わせを計算する（厳密解）

1 点は、Sonnet・medium で 1 体が 1 回動いたときの、まるばつゲームでの平均（455 回）。トークンの種類とモデルの重さは、
公開の API 価格の比で合わせる（PRICE）。契約の利用上限がこの比のとおりに減るとは限らないので、目安である。
費用の見込みは、記録があればその平均、少ないうちは下の見積もり（PRIOR）と混ぜる。
"""
import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import finished  # noqa: E402
import todo  # noqa: E402

JST = timezone(timedelta(hours=9))
# 100万トークンあたりの価格（ドル）：入力・出力・キャッシュの読み・キャッシュの書き（5分）。2026-12 の公開価格
PRICE = {"haiku": (0.10, 0.50, 0.01, 0.125), "sonnet": (2, 10, 0.10, 2.5), "opus": (4, 20, 0.20, 5)}
# Haiku 5.5 は、1 回の入力が 10 万トークンを超えると 5 倍になる
LONG = {"haiku": (100_000, 5)}
POINT = 0.05  # 1 点のドル換算
# 選べる組と、その良さの見積もり。良さは models.md で部隊が変えられる
QUALITY = {("haiku", "high"): 1.0, ("sonnet", "medium"): 1.5, ("sonnet", "high"): 2.0,
           ("opus", "high"): 3.0, ("sonnet", "max"): 3.0, ("opus", "max"): 4.0}
START = ("sonnet", "high")  # models.md ができるまでは、全員これで起こす
# 記録が少ないうちの見積もり（点）。モデルの比 × 深さの比。まるばつゲームの 690 回から
PRIOR_MODEL = {"haiku": 0.15, "sonnet": 1.0, "opus": 2.0}
PRIOR_EFFORT = {"low": 0.5, "medium": 1.0, "high": 2.6, "xhigh": 6.0, "max": 11.5}
PRIOR_RUNS = 3  # 見積もりを何回分の記録とみなすか
BUDGET = 40.0
DAYS = 14  # 見込みに使う記録の日数


def name_of(combo):
    return "・".join(combo)


def family(model):
    return next((m for m in PRICE if m in (model or "")), None)


# GitHub に書き込むコマンド（読むだけの view・list・checks などは数えない）
WRITES = re.compile(r"\bgh\s+(issue|pr)\s+(create|comment|review|merge|close|reopen|edit|ready)\b")


def when(text):
    try:
        return datetime.fromisoformat((text or "").replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def points(model, usage):
    """1 回の応答の費用（点）"""
    f = family(model)
    i, o, r, w = (usage.get(k) or 0 for k in
                  ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    p = PRICE[f]
    x = LONG[f][1] if f in LONG and i + r + w > LONG[f][0] else 1
    return x * (i * p[0] + o * p[1] + r * p[2] + w * p[3]) / 1e6 / POINT


# ---- 使った量 ----

COUNTS = ("runs", "minutes", "tools", "writes", "output", "points")


def is_error(d):
    """利用上限・認証の失敗などで、答えが返らなかった行か"""
    return bool(d.get("error") or d.get("isApiErrorMessage") or (d.get("message") or {}).get("model") == "<synthetic>")


def union_minutes(spans):
    """[(始まり, 終わり)] を重ねた長さ（分）。同時に動いていた分は 1 回だけ数える"""
    total, end = 0.0, None
    for a, b in sorted(spans):
        if end is None or a > end:
            total, end = total + (b - a).total_seconds(), b
        elif b > end:
            total, end = total + (b - end).total_seconds(), b
    return total / 60


def collect(transcripts, spans=None):
    """エージェントの会話の記録から、({(名前, モデル, 深さ): {COUNTS}}, 始まりの時刻)。数だけを数え、中身の文は残さない。
    spans にリストを渡すと、動いていた区間 (始まり, 終わり) を足す。エラーの行で区間を切るので、止まっていた間は入らない"""
    out, first = {}, None
    for root, _, files in os.walk(transcripts):
        for fn in files:
            if not re.fullmatch(r"agent-.*\.jsonl", fn):
                continue
            seen, key, times, tools, writes, live, on = {}, None, [], set(), set(), [], False
            for line in open(os.path.join(root, fn), encoding="utf-8", errors="replace"):
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(d, dict):
                    continue
                t = when(d.get("timestamp"))
                m = d.get("message")
                if t and is_error(d if isinstance(m, dict) else {**d, "message": {}}):
                    on = False
                elif t:
                    times.append(t)
                    if on:
                        live[-1][1] = max(live[-1][1], t)
                    else:
                        live.append([t, t])
                    on = True
                if not isinstance(m, dict) or d.get("type") != "assistant" or not m.get("usage") or not family(m.get("model")):
                    continue
                # 同じ応答が何行かに分かれるので、最後のものだけを数える
                seen[m.get("id")] = (m["model"], m["usage"])
                key = (d.get("attributionAgent"), family(m["model"]), d.get("effort"))
                for c in m.get("content") if isinstance(m.get("content"), list) else []:
                    if isinstance(c, dict) and c.get("type") == "tool_use":
                        tools.add(c.get("id"))
                        if c.get("name") == "Bash" and WRITES.search(str((c.get("input") or {}).get("command", ""))):
                            writes.add(c.get("id"))
            if not key or not all(key):
                continue
            r = out.setdefault(key, dict.fromkeys(COUNTS, 0))
            r["runs"] += 1
            r["minutes"] += union_minutes(live)
            if spans is not None:
                spans += [tuple(x) for x in live]
            r["tools"] += len(tools)
            r["writes"] += len(writes)
            r["output"] += sum(u.get("output_tokens") or 0 for _, u in seen.values())
            r["points"] += sum(points(m, u) for m, u in seen.values())
            first = min([first, *times]) if first else min(times, default=None)
    return out, first


def goals_of(repo, names):
    """制作の一覧。読めなければ空（数は残し、どの制作かだけが分からなくなる）"""
    try:
        return finished.goals(names, todo.fetch(repo, datetime.now(timezone.utc))) if repo else []
    except Exception as e:
        print(f"::warning::制作の一覧を読めなかった：{str(e)[:200]}", file=sys.stderr)
        return []


def lines_of(rows, run_id, start, goals=(), active=None):
    """usage/ に書く行。active は、この起動で部隊が動いていた時間（分）"""
    out = []
    g = finished.goal_at(list(goals), start)
    for (agent, model, effort), r in sorted(rows.items()):
        d = {"run_id": str(run_id), "time": start.astimezone(JST).isoformat(timespec="seconds"),
             "goal": g and g["number"], "goal_title": g and g["title"],
             "agent": agent, "model": model, "effort": effort}
        d.update({k: round(r[k], 2 if k == "points" else 1) if k in ("points", "minutes") else r[k] for k in COUNTS})
        if active is not None:
            d["active"] = round(active, 2)
        out.append(json.dumps(d, ensure_ascii=False) + "\n")
    return out


def day_file(records, start):
    d = os.path.join(records, "usage")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, start.astimezone(JST).strftime("%Y-%m-%d") + ".jsonl")


def record(records, transcripts, run_id, now, goals=()):
    spans = []
    rows, first = collect(transcripts, spans)
    if not rows:
        return 0
    start = first or now
    with open(day_file(records, start), "a", encoding="utf-8") as f:
        f.writelines(lines_of(rows, run_id, start, goals, union_minutes(spans)))
    return sum(r["points"] for r in rows.values())


def rebuild(records, runs, goals=(), since=None):
    """会話の記録がある起動の行を、作り直して入れ替える。会話の記録がない起動の行は、そのまま残す。
    since（リポジトリができた時）より前の起動は入れない（作り直す前の、別のリポジトリのもの）"""
    fresh = {}
    for run_id in sorted(os.listdir(runs)):
        spans = []
        rows, first = collect(os.path.join(runs, run_id), spans)
        if rows and first and (since is None or first >= since):
            fresh[run_id] = (first, lines_of(rows, run_id, first, goals, union_minutes(spans)))
    d = os.path.join(records, "usage")
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        path = os.path.join(d, f)
        kept = []
        for line in open(path, encoding="utf-8"):
            try:
                if str(json.loads(line).get("run_id")) in fresh:
                    continue
            except (ValueError, AttributeError):
                pass
            kept.append(line)
        with open(path, "w", encoding="utf-8") as out:
            out.writelines(kept)
    for start, lines in sorted(fresh.values(), key=lambda x: x[0]):
        with open(day_file(records, start), "a", encoding="utf-8") as out:
            out.writelines(lines)
    for f in os.listdir(d) if os.path.isdir(d) else []:
        if not os.path.getsize(os.path.join(d, f)):
            os.remove(os.path.join(d, f))
    return len(fresh)


def report(texts, goal=None):
    """活動の表。goal がなければ制作ごとの表も出す。goal を渡すと、その制作だけ（0 は制作の外）"""
    rows, titles, active = [], {0: "制作の外"}, {}
    for text in texts:
        for line in text.splitlines():
            try:
                d = json.loads(line)
                g = int(d.get("goal") or 0)
                row = (g, d["agent"], f"{d['model']}・{d['effort']}"), [float(d.get(k) or 0) for k in COUNTS]
            except (ValueError, KeyError, TypeError):
                continue
            if goal is None or g == goal:
                rows.append(row)
                # 起動ごとに 1 回だけ数える。active のない前の記録は、いちばん長く動いた体の時間とみなす
                active[d.get("run_id")] = max(active.get(d.get("run_id"), 0), float(d.get("active") or d.get("minutes") or 0))
                if g:
                    titles[g] = f"#{g} {d.get('goal_title') or ''}".strip().replace("|", "／")
    if not rows:
        return "使った量の記録はまだない"
    total = sum(v[-1] for _, v in rows) or 1

    def table(head, keys_of, order):
        sums = {}
        for k, v in rows:
            key = keys_of(k)
            sums[key] = [a + b for a, b in zip(sums.get(key, [0] * len(COUNTS)), v)]
        out = ["| " + " | ".join([*head, "回", "分", "道具", "書き込み", "書いたトークン", "点", "割合"]) + " |", "|---" * (len(head) + 7) + "|"]
        for key, v in sorted(sums.items(), key=order):
            out.append("| " + " | ".join([*map(str, key), *(f"{x:,.0f}" for x in v), f"{v[-1] / total:.0%}"]) + " |")
        return "\n".join(out)
    heavy = lambda x: (x[0][:-1], -x[1][-1])  # noqa: E731
    tables = [table(["モデル・深さ"], lambda k: (k[2],), heavy), table(["エージェント", "モデル・深さ"], lambda k: k[1:], heavy)]
    if goal is None:
        first = table(["制作"], lambda k: (titles[k[0]],), lambda x: x[0][0] == titles[0])
        tables.insert(0, first)
    m = round(sum(active.values()))
    tables.insert(0, f"総作業時間：{m // 60}時間{m % 60}分（部隊が実際に動いていた時間。利用上限などで止まっていた間は含まない）")
    return "\n\n".join(tables)


def usage_of(texts):
    """usage/ の文から {(名前, モデル, 深さ): (回数, 点の合計)}"""
    out = {}
    for text in texts:
        for line in text.splitlines():
            try:
                d = json.loads(line)
                k = (d["agent"], d["model"], d["effort"])
                n, p = out.get(k, (0, 0.0))
                out[k] = (n + int(d["runs"]), p + float(d["points"]))
            except (ValueError, KeyError, TypeError):
                continue
    return out


def estimate(usage, agent, combo):
    """1 回動いたときの見込み（点）。記録の平均と見積もりを、回数で混ぜる。"""
    prior = PRIOR_MODEL[combo[0]] * PRIOR_EFFORT[combo[1]]
    n, total = usage.get((agent,) + combo, (0, 0.0))
    return (prior * PRIOR_RUNS + total) / (PRIOR_RUNS + n)


# ---- 部隊が決める重み ----

def parse(text, names):
    """models.md から (重み {名前: 数}, 良さ {組: 数}, 書き方の誤り [行])"""
    weights, quality, bad = {}, dict(QUALITY), []
    combos = {name_of(c): c for c in QUALITY}
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if len(cells) < 2 or re.fullmatch(r"[-: ]*", cells[0]) or cells[0] in ("エージェント", "組"):
            continue
        key = cells[0].lower()
        if key not in names and key not in combos:
            bad.append(f"{cells[0]}：エージェントでも、選べる組（{'、'.join(combos)}）でもない")
            continue
        try:
            v = float(cells[1])
        except ValueError:
            bad.append(f"{cells[0]}：数で書く（いま「{cells[1]}」）")
            continue
        if not 0 <= v <= 5:
            bad.append(f"{cells[0]}：0 から 5 で書く（いま {cells[1]}）")
        elif key in combos:
            quality[combos[key]] = v
        elif key in weights:
            bad.append(f"{cells[0]}：2 回書かれている")
        else:
            weights[key] = v
    bad += [f"{n}：重みがない" for n in names if n not in weights]
    return weights, quality, bad


# ---- 割り当て ----

def solve(names, weights, quality, cost, budget):
    """枠の中で Σ 重み × 良さ を最大にする組み合わせ（多肢選択ナップサックの厳密解）。
    途中の (費用, 価値) のうち、ほかより安くて良いものに負けるものだけを捨てるので、最善を落とさない。
    同じ価値なら安いほう。いちばん安い組み合わせでも枠を超えるときは、それを返す。戻り値：({名前: 組}, 費用, 枠に収まったか)"""
    front = [(0.0, 0.0, ())]
    for n in names:
        new = [(c + cost[n][k], v + weights[n] * quality[k], pick + (k,)) for c, v, pick in front for k in quality]
        new.sort(key=lambda x: (x[0], -x[1]))
        kept, best = [], -1.0
        for x in new:
            if x[1] > best + 1e-9 and (x[0] <= budget + 1e-9 or not kept):
                kept.append(x)
                best = x[1]
        front = kept
    c, _, pick = max(front, key=lambda x: (x[1], -x[0])) if front[0][0] <= budget + 1e-9 else front[0]
    return dict(zip(names, pick)), c, c <= budget + 1e-9


def decide(names, text, usage, budget):
    """(割り当て, 見込み, 収まったか, 説明)。text が None なら、まだ部隊が決めていない"""
    if text is None:
        weights, quality, why = dict.fromkeys(names, 1.0), QUALITY, "部隊の重みがまだないので、全員同じ"
        pick = dict.fromkeys(names, START)
        total = sum(estimate(usage, n, START) for n in names)
        if total <= budget:
            return pick, total, True, why
    else:
        weights, quality, bad = parse(text, names)
        if bad:
            raise ValueError("、".join(bad))
        why = "部隊の重み（docs/backlog/models.md）から"
    cost = {n: {k: estimate(usage, n, k) for k in quality} for n in names}
    return solve(names, weights, quality, cost, budget) + (why,)


def summary(pick, total, fits, why, budget):
    groups = {}
    for n, k in pick.items():
        groups.setdefault(k, []).append(n)
    parts = [f"{name_of(k)}＝{'・'.join(v)}" for k, v in sorted(groups.items(), key=lambda x: -QUALITY[x[0]])]
    return (f"この往復の割り当て（{why}。見込み {total:.0f} 点、枠 {budget:.0f} 点{'' if fits else '。枠に収まらない'}）："
            + "、".join(parts))


def rewrite(text, combo):
    """定義の頭の model と effort を置き換える。"""
    head, sep, body = text[3:].partition("\n---")
    if not text.startswith("---") or not sep:
        raise ValueError("定義の頭が読めない")
    for key, value in zip(("model", "effort"), combo):
        head, n = re.subn(rf"(?m)^{key}:.*$", f"{key}: {value}", head)
        if n != 1:
            raise ValueError(f"{key} の行が 1 つではない")
    return "---" + head + sep + body


def names_in(d):
    return sorted(f[:-3] for f in os.listdir(d) if f.endswith(".md"))


def budget_of():
    raw = os.environ.get("AGENTORG_BUDGET", "").strip()
    try:
        v = float(raw or BUDGET)
        return v if 0 < v < float("inf") else BUDGET
    except ValueError:
        return BUDGET


def read(path):
    return open(path, encoding="utf-8").read() if path and os.path.exists(path) else None


def usage_dir(records, days=DAYS):
    d = os.path.join(records, "usage")
    return [read(os.path.join(d, f)) for f in sorted(os.listdir(d))[-days:]] if os.path.isdir(d) else []


def usage_git(days=DAYS):
    """records ブランチの使った量（手元に取ってある分）"""
    def git(*a):
        r = subprocess.run(["git", *a], capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else ""
    files = sorted(git("ls-tree", "--name-only", "origin/records", "usage/").split())[-days:]
    return [git("show", f"origin/records:{f}") for f in files]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["show", "report", "check", "record", "apply", "rebuild"])
    for x in ("--records", "--transcripts", "--run-id", "--models", "--agents", "--runs", "--repo"):
        ap.add_argument(x, default="")
    ap.add_argument("--goal", type=int, default=None)
    a = ap.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    agents = a.agents or os.path.join(root, ".claude", "agents")
    models = a.models or os.path.join(root, "docs", "backlog", "models.md")
    budget = budget_of()
    if a.what == "record":
        total = record(a.records, a.transcripts, a.run_id, datetime.now(timezone.utc), goals_of(a.repo, names_in(agents)))
        print(f"使った量：{total:.0f} 点")
        return 0
    if a.what == "rebuild":
        since = when(todo.gh(f"repos/{a.repo}")["created_at"])
        print(f"作り直した起動：{rebuild(a.records, a.runs, goals_of(a.repo, names_in(agents)), since)}")
        return 0
    if a.what == "report":
        every = 10_000
        print(report(usage_dir(a.records, every) if a.records else usage_git(every), a.goal))
        return 0
    names = names_in(agents)
    if a.what == "check":
        text = read(models)
        bad = parse(text, names)[2] if text is not None else []
        for b in bad:
            print(f"NG docs/backlog/models.md　{b}")
        print("割り当ての重みはまだない" if text is None else f"割り当ての重み：{len(names)} 体　誤り {len(bad)}")
        return 1 if bad else 0
    usage = usage_of(usage_dir(a.records) if a.records else usage_git())
    pick, total, fits, why = decide(names, read(models), usage, budget)
    if a.what == "apply":
        new = {n: rewrite(read(os.path.join(agents, n + ".md")), pick[n]) for n in names}
        for n, text in new.items():
            with open(os.path.join(agents, n + ".md"), "w", encoding="utf-8") as f:
                f.write(text)
        print(summary(pick, total, fits, why, budget))
        return 0
    print(summary(pick, total, fits, why, budget))
    print("\n1 回動いたときの見込み（点。かっこは記録の回数）\n\n| エージェント | " + " | ".join(map(name_of, QUALITY)) + " |")
    print("|---" * (len(QUALITY) + 1) + "|")
    for n in names:
        cells = [f"{estimate(usage, n, k):.1f}（{usage.get((n,) + k, (0,))[0]}）" + ("←" if pick[n] == k else "") for k in QUALITY]
        print(f"| {n} | " + " | ".join(cells) + " |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
