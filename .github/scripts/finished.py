#!/usr/bin/env python3
"""すべての活動が終わった作りたいもののうち、動画がまだないものの番号を出す（.github/workflows/movie.yml から呼ぶ）

  python3 finished.py --repo OWNER/NAME --agents .claude/agents

すべての活動が終わった＝次のすべてを満たすこと（憲法第6条10）。
- 人間が作りたいものの Issue を閉じた（受け入れた）
- 10体全員が、その Issue に「【名前】作業を終えた」と書いた
- そのあとに、chousei が全員そろったことを書いた
- 部隊の出した PR が 1 本も開いていない
- 起こす仕組みが動いても、待ってもいない（動いていれば、その終わりにもう一度確かめる）

番号を空白で区切って標準出力に出す（なければ空の行）。理由は標準エラーに出す。LLM は使わない。
"""
import argparse
import os
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import todo  # noqa: E402

TAG = "movie-issue-{}"


def goals(names, items):
    """制作（人間の作りたいもの）の始まりと終わり。[{number, title, start, end}]（古い順。続いていれば end は None）
    終わりは、全員の「作業を終えた」のあとに chousei がそろったことを書いた時。受け入れずに閉じたものは、閉じた時"""
    out = []
    for it in items:
        if it["pr"] or todo.author_of(it["title"]) is not None:
            continue
        end = None
        if it["state"] == "closed":
            said = [(t, b or "") for t, b in it["said"] if t]
            done = {}
            for t, b in said:
                m = todo.DONE.match(b)
                if m:
                    done[m.group(1)] = max(t, done.get(m.group(1), t))
            if not it["closed_by_human"]:
                end = it.get("closed")
            elif all(n in done for n in names):
                last = max(done[n] for n in names)
                end = min((t for t, b in said if t > last and todo.author_of(b) == "chousei"), default=None)
        out.append({"number": it["number"], "title": it["title"], "start": it["created"], "end": end})
    return sorted(out, key=lambda g: g["start"])


def goal_at(gs, t):
    """その時刻に続いていた制作。いくつか重なっていれば、あとから始まったもの。なければ None（制作の外）"""
    return next((g for g in reversed(gs) if g["start"] <= t and (g["end"] is None or t <= g["end"])), None)


def finished(names, items):
    """(終わった作りたいものの番号, 理由の行)"""
    out, why = [], []
    busy = [it["number"] for it in items if it["pr"] and it["state"] == "open" and todo.author_of(it["title"]) is not None]
    for it in items:
        if it["pr"] or it["state"] != "closed" or not it["closed_by_human"] or todo.author_of(it["title"]) is not None:
            continue
        num = it["number"]
        said = [(t, b or "") for t, b in it["said"] if t]
        done = {}
        for t, b in said:
            m = todo.DONE.match(b)
            if m:
                done[m.group(1)] = max(t, done.get(m.group(1), t))
        missing = [n for n in names if n not in done]
        if missing:
            why.append(f"#{num}：まだ宣言していない（{'・'.join(missing)}）")
            continue
        last = max(done[n] for n in names)
        if not any(t > last and todo.author_of(b) == "chousei" for t, b in said):
            why.append(f"#{num}：chousei が、全員そろったことをまだ書いていない")
            continue
        if busy:
            why.append(f"#{num}：部隊の PR が開いている（{'・'.join(f'#{n}' for n in busy)}）")
            continue
        out.append(num)
    return sorted(out), why


def has_movie(repo, num):
    try:
        todo.gh(f"repos/{repo}/releases/tags/{TAG.format(num)}")
        return True
    except RuntimeError as e:
        if "404" in str(e):
            return False
        raise


def waking(repo):
    """起こす仕組みが、動いているか待っている数"""
    runs = todo.gh(f"repos/{repo}/actions/workflows/agents.yml/runs?per_page=50")["workflow_runs"]
    return sum(r["status"] != "completed" for r in runs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--agents", required=True)
    a = ap.parse_args()
    names = sorted(f[:-3] for f in os.listdir(a.agents) if f.endswith(".md"))
    n = waking(a.repo)
    if n:
        print(f"起こす仕組みが動いている（{n}）。その終わりに確かめる", file=sys.stderr)
        print("")
        return 0
    nums, why = finished(names, todo.fetch(a.repo, datetime.now(timezone.utc)))
    for w in why:
        print(w, file=sys.stderr)
    left = []
    for num in nums:
        if has_movie(a.repo, num):
            print(f"#{num}：動画はもうある", file=sys.stderr)
        else:
            left.append(num)
    print(" ".join(map(str, left)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
