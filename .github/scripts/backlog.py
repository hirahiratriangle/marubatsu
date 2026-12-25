#!/usr/bin/env python3
"""受け入れ条件の変更が、実装とテストまで反映されているかを確かめる（憲法第6条15）

  python3 .github/scripts/backlog.py          全部を確かめる。食い違いがあれば 1 で終わる（test.yml が PR のたびに流す）
  python3 .github/scripts/backlog.py 番号     その作りたいものの、条件ごとのいまの印と状態も出す

読むだけで、何も書き換えない。LLM は使わない。
- 要件：docs/requirements/番号-….md の「受け入れ条件」の見出しの下の「- A1 …」
- バックログ：docs/backlog/番号.md の表（条件・優先・反復・状態・実装・テスト・印）。雛形は docs/backlog/TEMPLATE.md

印は、受け入れ条件の文と、その中に書かれた要件・ルール（R1・B1・D1 など）の文から計算した短い文字列。
条件やルールが変わると印も変わるので、「済」の行の印と食い違えば、実装とテストが古いままだと分かる。
要件を変える PR では、変わった条件の行を「未」に戻す。戻し忘れると、この確かめが通らない。
バックログのない要件（この決まりより前のもの）は、知らせるだけにする。
受け入れ条件には、一つずつ「確かめ方：」がいる（1.22.0。憲法第6条15）。条件の続きの行に書くので、確かめ方を変えても印が変わる。
"""
import hashlib
import os
import re
import sys

REQ = re.compile(r"(\d+)(?:-.*)?\.md")
BACK = re.compile(r"(\d+)\.md")
HEAD = re.compile(r"#+\s*(.+)")
ITEM = re.compile(r"[-*]\s+([ABDR]\d+)(?!\d)\s*(.*)")
REF = re.compile(r"(?<![A-Za-z0-9])([BDR]\d+)(?!\d)")
STATES = ("未", "済")
BY_HAND = "確かめ："
HOW = re.compile(r"確かめ方[：:]\s*\S")


def items_of(text):
    """要件の文から {番号: 文} と、受け入れ条件の番号の並び（重なりも残す）を取り出す。
    続きの行（字下げした行）も、その項目の文に入れる。"""
    texts, order = {}, []
    in_accept, now = False, None
    for line in (text or "").splitlines():
        h = HEAD.match(line)
        if h:
            in_accept, now = "受け入れ条件" in h.group(1), None
            continue
        m = ITEM.match(line)
        if m:
            key = m.group(1)
            # 受け入れ条件（A）は「受け入れ条件」の見出しの下だけ。ほかの所で触れた行は数えない
            now = key if (key[0] != "A" or in_accept) else None
            if now:
                if key[0] == "A":
                    order.append(key)
                texts[key] = m.group(2)
        elif now and line[:1] in (" ", "\t", "　") and line.strip():
            texts[now] += " " + line.strip()
        elif line.strip():
            now = None
    return texts, order


def mark_of(key, texts):
    """受け入れ条件の印。文の空白の違いは見ない。中に書かれた R・B・D の文も入れる（ルールの変更も伝える）。"""
    body = texts[key]
    parts = [body] + [f"{r}:{texts.get(r, '')}" for r in sorted(set(REF.findall(body)))]
    flat = "\n".join(re.sub(r"\s+", "", p) for p in parts)
    return hashlib.sha256(flat.encode("utf-8")).hexdigest()[:7]


def rows_of(text):
    """バックログの表の行。条件の欄が A と数字のものだけを読む。"""
    rows = []
    for line in (text or "").splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip().strip("`").strip() for c in line.strip().strip("|").split("|")]
        if not re.fullmatch(r"A\d+", cells[0]):
            continue
        cells += [""] * (7 - len(cells))
        rows.append(dict(zip(("key", "priority", "iteration", "state", "impl", "test", "mark"), cells)))
    return rows


def paths_of(cell):
    return [p.strip().strip("`") for p in re.split(r"[、,]|<br\s*/?>", cell) if p.strip().strip("`")]


def check(reqs, backs, exists=None):
    """reqs・backs：{番号: 文}。exists(path) でファイルがあるかを見る（None なら見ない）。
    戻り値：{番号: {"rows", "marks", "problems", "stale"}}。problems は確かめを止める食い違い、stale はそのうち古いままの条件"""
    out = {}
    for num in sorted(set(reqs) | set(backs)):
        texts, order = items_of(reqs.get(num))
        marks = {k: mark_of(k, texts) for k in order}
        rows = rows_of(backs.get(num))
        bad, stale = [], []
        if num in backs:
            if num not in reqs:
                bad.append("要件（docs/requirements/）がない")
            for k in sorted({k for k in order if order.count(k) > 1}):
                bad.append(f"{k}：要件に同じ番号が 2 つある")
            keys = [r["key"] for r in rows]
            for k in sorted({k for k in keys if keys.count(k) > 1}):
                bad.append(f"{k}：バックログに同じ番号が 2 つある")
            for k in marks:
                if k not in keys:
                    bad.append(f"{k}：バックログにない（受け入れ条件を足したら、行も足す）")
            for r in rows:
                k = r["key"]
                if k not in marks:
                    if num in reqs:
                        bad.append(f"{k}：要件にない（受け入れ条件をなくしたら、行もなくし、実装とテストを見直す）")
                    continue
                if r["state"] not in STATES:
                    bad.append(f"{k}：状態は「未」か「済」にする（いま「{r['state']}」）")
                if r["state"] != "済":
                    continue
                if r["mark"] != marks[k]:
                    stale.append(k)
                    bad.append(f"{k}：古いまま（「済」の印 {r['mark'] or 'なし'}、いまの条件の印 {marks[k]}）。"
                               "「未」に戻すか、実装とテストを確かめ直して印を写す")
                for name, cell in (("実装", r["impl"]), ("テスト", r["test"])):
                    if not cell:
                        bad.append(f"{k}：「済」なのに{name}の欄が空")
                    elif name == "テスト" and cell.startswith(BY_HAND):
                        continue
                    elif exists:
                        for p in paths_of(cell):
                            if not exists(p):
                                bad.append(f"{k}：{name}のファイルがない（{p}）")
        out[num] = {"rows": rows, "marks": marks, "problems": bad, "stale": stale}
    return out


def without_how(reqs, backs):
    """「確かめ方：」のない受け入れ条件。{番号: [条件]}。バックログのある要件だけを見る"""
    out = {}
    for num in backs:
        texts, order = items_of(reqs.get(num))
        bad = [k for k in dict.fromkeys(order) if not HOW.search(texts[k])]
        if bad:
            out[num] = bad
    return out


def read_dir(d, pattern):
    """{番号: 文}。同じ番号の要件がいくつかあれば、つなげて読む。"""
    out = {}
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        m = pattern.fullmatch(f)
        if m:
            with open(os.path.join(d, f), encoding="utf-8") as fh:
                n = int(m.group(1))
                out[n] = out.get(n, "") + fh.read() + "\n"
    return out


def main(argv):
    only = int(argv[0]) if argv else None
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    reqs = read_dir(os.path.join(root, "docs", "requirements"), REQ)
    backs = read_dir(os.path.join(root, "docs", "backlog"), BACK)
    res = check(reqs, backs, lambda p: os.path.isfile(os.path.join(root, p)))
    if only is not None and only not in res:
        print(f"#{only} の要件もバックログもない")
        return 1
    ng = 0
    how = without_how(reqs, backs)
    for num, r in res.items():
        if only is not None and num != only:
            continue
        if num not in backs:
            print(f"#{num}：バックログがない（docs/backlog/{num}.md）")
        else:
            done = sum(x["state"] == "済" for x in r["rows"])
            print(f"#{num}：済 {done}/{len(r['rows'])}　食い違い {len(r['problems'])}")
        for p in r["problems"]:
            print(f"  NG {p}")
        for k in how.get(num, []):
            print(f"  NG {k}：「確かめ方：」がない（条件の次の行に字下げして書く。憲法第6条15）")
        ng += len(r["problems"]) + len(how.get(num, []))
        if only is not None:
            state = {x["key"]: x["state"] for x in r["rows"]}
            for k, m in r["marks"].items():
                print(f"  {k} 印 {m} {state.get(k, '行なし')}")
    if not res:
        print("要件とバックログはまだない")
    return 1 if ng else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
