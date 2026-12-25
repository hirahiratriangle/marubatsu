#!/usr/bin/env python3
"""利用上限で止まった起動を、上限が戻る時刻に起こし直すための時刻を出す（.github/workflows/resume.yml から呼ぶ）

  python3 resume.py when --records DIR
      records ブランチの wakes/ の、いちばん新しい起動の記録を見る。それが「終わり」で、利用上限のエラー
      （5 時間の上限・週の上限）で終わっていれば、上限が戻る時刻（UTC、ISO 形式）を出す。
      そうでなければ（そのあとに起動が始まっている・上限ではない・記録がない）何も出さない。

上限が戻る時刻は、Claude Code が返すエラーの文から読む。文は 2 通りある（2026-12 に記録に残ったもの）：
  You've hit your 5-hour limit · resets 3:20pm (UTC)
  You've hit your weekly limit · resets Dec 24, 6pm (UTC)
日付のないものは、起動が終わった時刻のあとで、いちばん早いその時刻とする。時刻を読めないときは、終わった時刻の
5 時間あと（5 時間の上限の長さ）とする。起こし直しても上限が戻っていなければ、また上限で終わって、ここから読み直す。

2026-12-21 依頼者：定時の起動（平日の 9〜21 時）をやめる。時刻を手がかりに起こす意味があるのは、利用上限からの
戻りだけなので、それを起動の終わりという出来事から扱う。LLM は使わない。誰を起こすかも選ばない（全員を起こす）。
"""
import argparse
import glob
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun",
                                      "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
RESETS = re.compile(r"resets\s+(?:(?P<mon>[A-Za-z]{3})[a-z]*\.?\s+(?P<day>\d{1,2}),?\s+)?"
                    r"(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>am|pm)?\s*\((?P<tz>[^)]+)\)", re.I)
LIMIT = re.compile(r"hit your .*limit|rate.?limit|usage limit", re.I)
FALLBACK = timedelta(hours=5)


def when(text):
    try:
        t = datetime.fromisoformat((text or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def zone(name):
    name = name.strip()
    if name.upper() in ("UTC", "GMT"):
        return timezone.utc
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        return None


def reset_at(text, ended):
    """エラーの文から、上限が戻る時刻（UTC）。読めなければ None。ended は起動が終わった時刻"""
    m = RESETS.search(text or "")
    if not m:
        return None
    tz = zone(m.group("tz"))
    if tz is None:
        return None
    h, mi, ap = int(m.group("h")), int(m.group("m") or 0), (m.group("ap") or "").lower()
    if ap == "pm" and h != 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    if h > 23 or mi > 59:
        return None
    base = ended.astimezone(tz)
    if m.group("mon"):
        mon = MONTHS.get(m.group("mon").lower()[:3])
        if not mon:
            return None
        try:
            t = base.replace(month=mon, day=int(m.group("day")), hour=h, minute=mi, second=0, microsecond=0)
        except ValueError:
            return None
        if t < base - timedelta(days=1):  # 年をまたぐ（12 月に「Jan 2」と出たとき）
            t = t.replace(year=t.year + 1)
    else:
        t = base.replace(hour=h, minute=mi, second=0, microsecond=0)
        if t <= base:
            t += timedelta(days=1)
    return t.astimezone(timezone.utc)


def latest(records):
    """wakes/ の中で、いちばん新しい始まりか終わりの記録（日付のファイルの順・行の順）"""
    last = None
    for path in sorted(glob.glob(os.path.join(records, "wakes", "*.jsonl"))):
        for line in open(path, encoding="utf-8"):
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(rec, dict) and rec.get("phase") in ("start", "end"):
                last = rec
    return last


def limited(rec):
    """その終わりの記録が、利用上限で終わったか。上限のエラーの文（なければ空）"""
    for e in rec.get("errors") or []:
        text = e.get("text") or ""
        if e.get("kind") == "rate_limit" or e.get("status") == 429 or LIMIT.search(text):
            return text or "（上限）"
    return ""


def resume_time(records):
    rec = latest(records)
    if not rec or rec.get("phase") != "end":
        return None
    text = limited(rec)
    if not text:
        return None
    ended = when(rec.get("time")) or datetime.now(timezone.utc)
    texts = [e.get("text") or "" for e in rec.get("errors") or []]
    times = [t for t in (reset_at(x, ended) for x in texts) if t]
    return max(times) if times else ended.astimezone(timezone.utc) + FALLBACK


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("when")
    w.add_argument("--records", required=True)
    a = p.parse_args()
    t = resume_time(a.records)
    if t:
        print(t.strftime("%Y-%m-%dT%H:%M:%SZ"))


if __name__ == "__main__":
    sys.exit(main())
