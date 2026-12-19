#!/usr/bin/env python3
"""10体それぞれを、どのモデル・どの考える深さで起こすかを、数値最適化で決める（憲法第6条16）

  allocate.py show                              割り当てと、使った量の表を出す（エージェントも動かしてよい。読むだけ）
  allocate.py check                             docs/backlog/models.md の書き方を確かめる（test.yml が流す）
  allocate.py record --records DIR --transcripts DIR --run-id ID
                                                この起動で使った量を usage/〈日本時間の日付〉.jsonl に残す（agents.yml）
  allocate.py apply --records DIR --models FILE --agents DIR
                                                割り当てを計算し、作業場所の定義の model・effort を書き換える（agents.yml）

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
DAYS = 14


def name_of(combo):
    return "・".join(combo)


def family(model):
    return next((m for m in PRICE if m in (model or "")), None)


def points(model, usage):
    """1 回の応答の費用（点）"""
    f = family(model)
    i, o, r, w = (usage.get(k) or 0 for k in
                  ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
    p = PRICE[f]
    x = LONG[f][1] if f in LONG and i + r + w > LONG[f][0] else 1
    return x * (i * p[0] + o * p[1] + r * p[2] + w * p[3]) / 1e6 / POINT


# ---- 使った量 ----

def collect(transcripts):
    """エージェントの会話の記録から、{(名前, モデル, 深さ): {runs, output, points}}。中身の文は読まない。"""
    out = {}
    for root, _, files in os.walk(transcripts):
        for fn in files:
            if not re.fullmatch(r"agent-.*\.jsonl", fn):
                continue
            seen, key = {}, None
            for line in open(os.path.join(root, fn), encoding="utf-8", errors="replace"):
                try:
                    d = json.loads(line)
                except json.JSONDecodeError:
                    continue
                m = d.get("message") if isinstance(d, dict) else None
                if not isinstance(m, dict) or d.get("type") != "assistant" or not m.get("usage") or not family(m.get("model")):
                    continue
                # 同じ応答が何行かに分かれるので、最後のものだけを数える
                seen[m.get("id")] = (m["model"], m["usage"])
                key = (d.get("attributionAgent"), family(m["model"]), d.get("effort"))
            if key and all(key):
                r = out.setdefault(key, {"runs": 0, "output": 0, "points": 0.0})
                r["runs"] += 1
                r["output"] += sum(u.get("output_tokens") or 0 for _, u in seen.values())
                r["points"] += sum(points(m, u) for m, u in seen.values())
    return out


def record(records, transcripts, run_id, now):
    rows = collect(transcripts)
    if not rows:
        return 0
    d = os.path.join(records, "usage")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, now.astimezone(JST).strftime("%Y-%m-%d") + ".jsonl"), "a", encoding="utf-8") as f:
        for (agent, model, effort), r in sorted(rows.items()):
            f.write(json.dumps({"run_id": run_id, "agent": agent, "model": model, "effort": effort, "runs": r["runs"],
                                "output": r["output"], "points": round(r["points"], 2)}, ensure_ascii=False) + "\n")
    return sum(r["points"] for r in rows.values())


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


def usage_dir(records):
    d = os.path.join(records, "usage")
    return [read(os.path.join(d, f)) for f in sorted(os.listdir(d))[-DAYS:]] if os.path.isdir(d) else []


def usage_git():
    """records ブランチの使った量（手元に取ってある分）"""
    def git(*a):
        r = subprocess.run(["git", *a], capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else ""
    files = sorted(git("ls-tree", "--name-only", "origin/records", "usage/").split())[-DAYS:]
    return [git("show", f"origin/records:{f}") for f in files]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["show", "check", "record", "apply"])
    for x in ("--records", "--transcripts", "--run-id", "--models", "--agents"):
        ap.add_argument(x, default="")
    a = ap.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    agents = a.agents or os.path.join(root, ".claude", "agents")
    models = a.models or os.path.join(root, "docs", "backlog", "models.md")
    budget = budget_of()
    if a.what == "record":
        total = record(a.records, a.transcripts, a.run_id, datetime.now(timezone.utc))
        print(f"使った量：{total:.0f} 点")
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
