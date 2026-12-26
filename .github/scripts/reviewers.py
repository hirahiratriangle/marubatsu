#!/usr/bin/env python3
"""develop へのPRを、だれが見るか・どのPRのあとに見るかを決める（憲法第6条6・15）。

  python3 .github/scripts/reviewers.py 番号 --repo OWNER/NAME     そのPRを見る者と、先に入るべきPRを出す（読むだけ）

guard.py（マージの条件）・todo.py（やること）が、同じこの判定を使う。
LLM は使わない。変わったファイルと行だけを見る。迷うものは、すべて「全員（9体）」にする。

- 3体で見るもの：変わるファイルが tests/・test.sh・docs/ だけで、次のどれにも触れないもの
    要件（docs/requirements/）の、受け入れ条件・要件・ルールの行（A・R・B・D と番号）と、その続きの行・見出し「受け入れ条件」
    設計（docs/design/）、割り当ての重み（docs/backlog/models.md）
- 見る3体：test・hantai・youken。出した者がこの中にいれば、seika、shugo の順に代わりが入る
- ほかの者も、反対は書ける（だれの反対でも止まる）。「【名前】全員で見る」と書けば、そのPRは全員で見る
- 先に入るべきPR：本文の「もとのPR：#番号」。それがマージされるまで、立場を求めず、マージもしない

2026-12-25 依頼者：制作の質を落とさずに、使う量を減らす。前の制作では、テストの穴を見つけたのは hantai、本物の不具合が
見つかったのは受け入れのPR（全員で見る）だった。動き・要件・設計・受け入れは、今までどおり全員で見る。
"""
import argparse
import json
import re
import subprocess
import sys

LIGHT = ("test", "hantai", "youken", "seika", "shugo")  # この順に、出した者を除いて 3 体
COUNT = 3
MAX_FILES = 100  # これ以上は一度に読めないので、全員で見る
# 要件のファイルで、変わったら全員で見る行（差分の + か - の行）
CRITERIA = re.compile(r"[+-](?:\s*[-*]\s+[ABDR]\d+(?!\d)|[ \t　]+\S|#+.*受け入れ条件)")
ALL = re.compile(r"\s*【([a-z]+)】\s*全員で見る")
BASE = re.compile(r"もとのPR[：:]\s*((?:#\d+[、,\s]*)+)")


def is_light(files):
    """files：[{"filename", "patch", "previous_filename"}]（GitHub の pulls/番号/files）。3体で見てよいか"""
    if not files or len(files) >= MAX_FILES:
        return False
    for f in files:
        for name in filter(None, (f.get("filename"), f.get("previous_filename"))):
            if not (name.startswith(("tests/", "docs/")) or name == "test.sh"):
                return False
            if name.startswith("docs/design/") or name == "docs/backlog/models.md":
                return False
            if name.startswith("docs/requirements/"):
                patch = f.get("patch")
                if not patch or f.get("status") in ("added", "removed", "renamed"):
                    return False
                if any(CRITERIA.match(line) for line in patch.splitlines()):
                    return False
    return True


def reviewers(names, proposer, files, said=()):
    """そのPRに立場を表す者。names は全員、said は (…, 本文) か本文の並び（「全員で見る」を読む）"""
    others = [n for n in names if n != proposer]
    if not files or not is_light(files):
        return others
    for s in said:
        m = ALL.match((s if isinstance(s, str) else s[-1]) or "")
        if m and m.group(1) in names:
            return others
    few = [n for n in LIGHT if n in others][:COUNT]
    return few if len(few) == COUNT else others


def bases(body):
    """本文の「もとのPR：#33」の番号"""
    return sorted({int(n) for m in BASE.finditer(body or "") for n in re.findall(r"#(\d+)", m.group(1))})


def gh(path):
    out = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip())
    return json.loads(out.stdout or "null")


def files_of(repo, number):
    return gh(f"repos/{repo}/pulls/{number}/files?per_page={MAX_FILES}")


def base_states(repo, body):
    """もとのPRの (まだマージされていないものの番号, 最後にマージされた時刻の文字列)。時刻は、なければ None"""
    got = {n: gh(f"repos/{repo}/pulls/{n}").get("merged_at") for n in bases(body)}
    return [n for n, t in got.items() if not t], max((t for t in got.values() if t), default=None)


def waiting(repo, body):
    """もとのPRのうち、まだマージされていないものの番号"""
    return base_states(repo, body)[0]


def same_since(commits, same):
    """立場を数え始める時刻。最後のコミットから古いほうへ、PRが変えるファイルの中身が完全に同じあいだ、さかのぼる（第6条6）。
    develop を取り込んだだけのコミットで、立場の書き直しをさせないため。
    commits：[(時刻, sha)]、same(前の sha, 最後の sha)：中身が同じか（分からなければ False）。
    比べられないときは、最後のコミットの時刻を返す（書き直しを求める側に倒す）"""
    order = sorted(commits, key=lambda c: c[0])
    since, head = order[-1]
    if commits[-1][1] != head:  # 並びと日時が食い違うもの（日時の古いコミットなど）は、さかのぼらない
        return since
    for t, sha in reversed(order[:-1]):
        if not same(sha, head):
            break
        since = t
    return since


def same_by(base, get):
    """same_since に渡す same。base（マージ先）から分かれたあとに、前か最後のどちらかで変わっていたファイルのすべてが、
    同じ中身（blob）・同じ種類（実行できるかなど）なら True。両方で見るのは、もとのPRの上に積んだPRでは、もとのPRがマージされると
    変わるファイルの一覧が減るため（まるばつゲームの #21）"""
    trees, changed = {}, {}

    def read(sha):
        if sha not in trees:
            files = (get(f"compare/{base}...{sha}") or {}).get("files")
            tree = get(f"git/trees/{sha}?recursive=1") or {}
            ok = files is not None and len(files) < 300 and tree.get("tree") and not tree.get("truncated")  # 300 件までしか返らない
            changed[sha] = {n for f in files for n in (f.get("filename"), f.get("previous_filename")) if n} if ok else None
            trees[sha] = {x["path"]: (x.get("mode"), x.get("sha")) for x in tree["tree"]} if ok else None
        return trees[sha], changed[sha]

    def same(old, head):
        (a, fa), (b, fb) = read(old), read(head)
        return bool(a and b) and all(a.get(f) == b.get(f) for f in fa | fb)
    return same


def main():
    p = argparse.ArgumentParser()
    p.add_argument("number", type=int)
    p.add_argument("--repo", required=True)
    a = p.parse_args()
    pr = gh(f"repos/{a.repo}/pulls/{a.number}")
    said = [c.get("body") for c in gh(f"repos/{a.repo}/issues/{a.number}/comments?per_page=100")]
    light = is_light(files_of(a.repo, a.number)) and not any(ALL.match(s or "") for s in said)
    print("見る者：" + ("、".join(LIGHT[:COUNT]) + "（出した者がいれば seika・shugo が代わる）" if light else "出した者以外の全員"))
    left = waiting(a.repo, pr.get("body"))
    print("先に入るべきPR：" + ("、".join(f"#{n}" for n in left) if left else "なし"))


if __name__ == "__main__":
    sys.exit(main())
