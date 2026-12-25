#!/usr/bin/env python3
"""allocate.py の確かめ。  python3 .github/scripts/test_allocate.py"""
import itertools
import json
import os
import random
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import allocate as al  # noqa: E402

ok, ng = 0, []


def case(name, got, want):
    global ok
    if got == want:
        ok += 1
    else:
        ng.append(f"{name}：{got!r} ≠ {want!r}")


N = ["a", "b", "c"]
Q = al.QUALITY


def value(pick, w, q):
    return sum(w[n] * q[pick[n]] for n in pick)


# 全部の組み合わせを数えた答えと、計算した答えが同じか（200 通り、種は固定）
rnd = random.Random(1)
same = True
for _ in range(200):
    w = {n: rnd.choice([0, 1, 2, 3.5, 5]) for n in N}
    q = {k: rnd.uniform(0, 5) for k in Q}
    cost = {n: {k: rnd.uniform(0.1, 20) for k in Q} for n in N}
    budget = rnd.uniform(1, 45)
    best = None
    for combo in itertools.product(Q, repeat=len(N)):
        c = sum(cost[n][k] for n, k in zip(N, combo))
        if c <= budget:
            best = max(best or 0, value(dict(zip(N, combo)), w, q))
    pick, c, fits = al.solve(N, w, q, cost, budget)
    if best is None:
        same &= not fits and abs(c - sum(min(cost[n].values()) for n in N)) < 1e-6
    else:
        same &= fits and c <= budget + 1e-6 and abs(value(pick, w, q) - best) < 1e-6
case("総当たりの最善と同じ（200 通り）", same, True)

flat = {n: {k: al.estimate({}, n, k) for k in Q} for n in N}
pick, _, _ = al.solve(N, {"a": 5, "b": 1, "c": 1}, Q, flat, 24)
case("重みの大きい者に、重い組が行く", (Q[pick["a"]] > Q[pick["b"]], Q[pick["a"]] > Q[pick["c"]]), (True, True))
pick, _, _ = al.solve(N, {"a": 0, "b": 0, "c": 0}, Q, flat, 999)
case("重みがなければ、いちばん安い組", set(pick.values()), {("haiku", "high")})

# 部隊の重みがまだないとき
pick, _, fits, _ = al.decide(N, None, {}, 40)
case("はじめは全員 Sonnet・high", (set(pick.values()), fits), ({("sonnet", "high")}, True))
case("はじめでも、枠を超えるなら下げる", al.decide(N, None, {}, 3)[1] <= 3, True)
case("どうしても収まらなければ、いちばん安い組で知らせる", al.decide(N, None, {}, 0.1)[2], False)

# 重みの表
W = "| エージェント | 重み | 理由 |\n|---|---|---|\n| a | 3 | 要件 |\n| b | 1 | |\n| c | 0 | |\n"
case("重みを読む", al.parse(W, N)[0], {"a": 3, "b": 1, "c": 0})
case("書き方に誤りがない", al.parse(W, N)[2], [])
case("良さを部隊が変えられる", al.parse(W + "\n| 組 | 良さ |\n|---|---|\n| opus・max | 5 |\n", N)[1][("opus", "max")], 5)
case("足りない者は誤り", len(al.parse("| a | 3 | |\n", N)[2]), 2)
case("範囲の外は誤り", len(al.parse(W.replace("| 3 |", "| 9 |"), N)[2]) > 0, True)
case("NaN は誤り", len(al.parse(W.replace("| 3 |", "| nan |"), N)[2]) > 0, True)
case("知らない名前は誤り", len(al.parse(W + "| z | 1 | |\n", N)[2]), 1)
case("2 回書けば誤り", len(al.parse(W + "| a | 1 | |\n", N)[2]), 1)

# 見込み
case("記録がなければ見積もり", al.estimate({}, "a", ("opus", "max")), 23.0)
case("記録が増えれば記録に近づく", round(al.estimate({("a", "opus", "max"): (997, 997 * 5.0)}, "a", ("opus", "max")), 1), 5.1)

# 定義の書き換え
D = "---\nname: a\nmodel: sonnet\neffort: high\nisolation: worktree\n---\n\n# 本文\nmodel: そのまま\n"
case("頭の model と effort だけを変える", al.rewrite(D, ("opus", "max")),
     D.replace("model: sonnet", "model: opus").replace("effort: high", "effort: max"))
try:
    al.rewrite(D.replace("effort: high\n", ""), ("opus", "max"))
    case("行がなければ止める", "通った", "止まる")
except ValueError:
    case("行がなければ止める", True, True)

# 会話の記録から数える
with tempfile.TemporaryDirectory() as t:
    u = {"input_tokens": 0, "output_tokens": 1000, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    row = lambda i, out, sec=0, **k: json.dumps({"type": "assistant", "attributionAgent": "a", "effort": "high",  # noqa: E731
                                        "timestamp": f"2026-12-18T16:00:{sec:02d}.000Z",
                                        "message": dict({"id": i, "model": "claude-sonnet-5-5", "usage": dict(u, output_tokens=out)}, **k)})
    os.makedirs(os.path.join(t, "x", "subagents"))
    with open(os.path.join(t, "x", "subagents", "agent-1.jsonl"), "w", encoding="utf-8") as f:
        use = lambda i, cmd: {"type": "tool_use", "id": i, "name": "Bash", "input": {"command": cmd}}  # noqa: E731
        f.write("\n".join([row("m1", 10, content=[use("t1", "gh issue view 1")]), row("m1", 1000, content=[use("t1", "gh issue view 1")]),
                           row("m2", 4000, 30, content=[use("t2", "gh pr comment 3 --body x"), use("t3", "ls")]), row("m3", 9, model="<synthetic>"), "壊れた行"]))
    with open(os.path.join(t, "x", "parent.jsonl"), "w", encoding="utf-8") as f:
        f.write(row("p", 99999))
    got, first = al.collect(t)
    v = got[("a", "sonnet", "high")]
    case("時間・道具・書き込みを数える", (v["minutes"], v["tools"], v["writes"]), (0.5, 3, 1))
    case("同じ応答は 1 回、親は数えない", {k: (v["runs"], v["output"], round(v["points"], 6)) for k, v in got.items()},
         {("a", "sonnet", "high"): (1, 5000, 1.0)})
    al.record(t, t, "1", al.datetime.now(al.timezone.utc))
    case("残した量を読み戻せる", al.usage_of(al.usage_dir(t)), {("a", "sonnet", "high"): (1, 1.0)})
    case("日本時間の日付のファイルに残す", os.listdir(os.path.join(t, "usage")), ["2026-12-19.jsonl"])
    case("活動の表に出る", "| a | sonnet・high | 1 | 0 | 3 | 1 | 5,000 | 1 | 100% |" in al.report(al.usage_dir(t)), True)
    gs = [{"number": 7, "title": "作る", "start": al.when("2026-12-18T15:00:00Z"), "end": al.when("2026-12-18T17:00:00Z")}]
    al.record(t, t, "2", al.datetime.now(al.timezone.utc), gs)
    text = al.report(al.usage_dir(t))
    case("制作ごとに分ける", ("| #7 作る | 1 |" in text, "| 制作の外 | 1 |" in text), (True, True))
    case("制作を選べる", ("| 制作 |" in al.report(al.usage_dir(t), 7), al.report(al.usage_dir(t), 8)), (False, "使った量の記録はまだない"))
    os.remove(os.path.join(t, "usage", "2026-12-19.jsonl"))
    with open(os.path.join(t, "usage", "2026-12-19.jsonl"), "a", encoding="utf-8") as f:
        f.write('{"run_id": "9", "agent": "a", "model": "opus", "effort": "max", "runs": 1, "output": 1, "points": 7}\n')
    os.makedirs(os.path.join(t, "runs"))
    os.rename(os.path.join(t, "x"), os.path.join(t, "runs", "1"))
    case("リポジトリができる前の起動は入れない", al.rebuild(t, os.path.join(t, "runs"), since=al.when("2026-12-19T00:00:00Z")), 0)
    al.rebuild(t, os.path.join(t, "runs"))
    al.rebuild(t, os.path.join(t, "runs"))
    case("作り直しても重ならず、会話の記録がない起動は残る", al.usage_of(al.usage_dir(t)),
         {("a", "sonnet", "high"): (1, 1.0), ("a", "opus", "max"): (1, 7.0)})
# 実際に動いていた時間：重なりは 1 回だけ、上限などのエラーで止まっていた間は入れない
M = lambda m: al.when(f"2026-12-18T16:{m:02d}:00Z")  # noqa: E731
case("重なりは 1 回だけ数える", al.union_minutes([(M(0), M(10)), (M(5), M(12)), (M(20), M(21)), (M(6), M(7))]), 13.0)
case("動いていなければ 0", al.union_minutes([]), 0)
with tempfile.TemporaryDirectory() as t:
    line = lambda a, m, **k: json.dumps(dict({"type": "assistant", "attributionAgent": a, "effort": "high", "timestamp": f"2026-12-18T16:{m:02d}:00Z",  # noqa: E731
                                              "message": {"id": f"{a}{m}", "model": "claude-sonnet-5-5", "usage": {"output_tokens": 1}}}, **k))
    limit = lambda a, m: line(a, m, error="rate_limit", message={"id": "e", "model": "<synthetic>", "usage": {}})  # noqa: E731
    for n, rows in {"1": [line("a", 0), line("a", 10)], "2": [line("b", 5), line("b", 12), limit("b", 40), line("b", 50), line("b", 53)]}.items():
        with open(os.path.join(t, f"agent-{n}.jsonl"), "w", encoding="utf-8") as f:
            f.write("\n".join(rows))
    spans = []
    got, _ = al.collect(t, spans)
    case("上限で止まっていた間は、体の時間に入れない", got[("b", "sonnet", "high")]["minutes"], 10.0)
    case("部隊が動いていた時間", al.union_minutes(spans), 15.0)
    al.record(t, t, "1", al.datetime.now(al.timezone.utc))
    case("どの行にも同じ時間を書く", [json.loads(x)["active"] for x in al.usage_dir(t)[0].splitlines()], [15.0, 15.0])
    case("表では起動ごとに 1 回だけ足す", "総作業時間：0時間15分" in al.report(al.usage_dir(t)), True)
case("壊れた行は飛ばす", al.usage_of(['{"agent": "a"}\nx']), {})
case("長い入力の Haiku は重い", round(al.points("claude-haiku-5-5", {"input_tokens": 200000}) / al.points("claude-haiku-5-5", {"input_tokens": 50000})), 20)

print(f"{ok + len(ng)}件中 {ok}件が想定どおり")
for x in ng:
    print("NG", x)
sys.exit(1 if ng else 0)
