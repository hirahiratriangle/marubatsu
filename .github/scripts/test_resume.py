#!/usr/bin/env python3
"""resume.py の確かめ。GitHub は読まない。  python3 .github/scripts/test_resume.py"""
import json
import os
import sys
import tempfile
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import resume  # noqa: E402

ok = 0
ng = []


def case(name, got, want):
    global ok
    if got == want:
        ok += 1
    else:
        ng.append(f"{name}：{got!r} ≠ {want!r}")


U = lambda *a: datetime(*a, tzinfo=timezone.utc)  # noqa: E731
# 文から時刻を読む（記録に残った形）
case("5 時間・分あり", resume.reset_at("You've hit your 5-hour limit · resets 3:20pm (UTC)", U(2026, 12, 20, 11, 5)), U(2026, 12, 20, 15, 20))
case("5 時間・午前", resume.reset_at("resets 4:40am (UTC)", U(2026, 12, 20, 0, 16)), U(2026, 12, 20, 4, 40))
case("その時刻を過ぎていれば次の日", resume.reset_at("resets 4:40am (UTC)", U(2026, 12, 20, 5, 0)), U(2026, 12, 21, 4, 40))
case("週・日付あり", resume.reset_at("You've hit your weekly limit · resets Dec 24, 6pm (UTC)", U(2026, 12, 20, 21, 16)), U(2026, 12, 24, 18, 0))
case("週・同じ日は日付なし", resume.reset_at("You've hit your weekly limit · resets 6pm (UTC)", U(2026, 12, 24, 5, 41)), U(2026, 12, 24, 18, 0))
case("年をまたぐ", resume.reset_at("resets Jan 2, 9am (UTC)", U(2026, 12, 30, 1, 0)), U(2027, 1, 2, 9, 0))
case("12pm は正午", resume.reset_at("resets 12pm (UTC)", U(2026, 12, 20, 1, 0)), U(2026, 12, 20, 12, 0))
case("12am は 0 時", resume.reset_at("resets 12:30am (UTC)", U(2026, 12, 20, 1, 0)), U(2026, 12, 21, 0, 30))
case("ほかの時間帯", resume.reset_at("resets 9am (Asia/Tokyo)", U(2026, 12, 20, 1, 0)), U(2026, 12, 21, 0, 0))
case("読めない文", resume.reset_at("You've hit your limit", U(2026, 12, 20)), None)
case("知らない時間帯", resume.reset_at("resets 9am (Mars/Base)", U(2026, 12, 20)), None)


def records(*lines):
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "wakes"))
    by_day = {}
    for day, rec in lines:
        by_day.setdefault(day, []).append(rec)
    for day, recs in by_day.items():
        with open(os.path.join(d, "wakes", day + ".jsonl"), "w", encoding="utf-8") as f:
            for r in recs:
                f.write((r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)) + "\n")
    return d


LIM = {"kind": "rate_limit", "status": None, "text": "You've hit your 5-hour limit · resets 3:20pm (UTC)", "count": 3}
end = lambda t, errors: {"phase": "end", "time": t, "run_id": "1", "errors": errors}  # noqa: E731
start = lambda t: {"phase": "start", "time": t, "run_id": "2"}  # noqa: E731
case("上限で終わった", resume.resume_time(records(("2026-12-20", end("2026-12-20T20:05:29+09:00", [LIM])))), U(2026, 12, 20, 15, 20))
case("429 の結果だけでも上限", resume.resume_time(records(("2026-12-20", end("2026-12-20T20:05:29+09:00",
     [{"kind": "結果", "status": 429, "text": "resets 3:20pm (UTC)"}])))), U(2026, 12, 20, 15, 20))
case("上限でないエラー", resume.resume_time(records(("2026-12-20", end("2026-12-20T20:05:29+09:00",
     [{"kind": "標準エラー", "status": None, "text": "認証に失敗"}])))), None)
case("エラーなし", resume.resume_time(records(("2026-12-20", end("2026-12-20T20:05:29+09:00", [])))), None)
case("そのあとに起動が始まっている", resume.resume_time(records(("2026-12-20", end("2026-12-20T20:05:29+09:00", [LIM])),
     ("2026-12-21", start("2026-12-21T05:56:49+09:00")))), None)
case("日をまたいだ新しい終わりを見る", resume.resume_time(records(("2026-12-20", end("2026-12-20T20:05:29+09:00", [])),
     ("2026-12-21", end("2026-12-21T06:16:55+09:00", [dict(LIM, text="You've hit your weekly limit · resets Dec 24, 6pm (UTC)")])))),
     U(2026, 12, 24, 18, 0))
case("時刻を読めなければ 5 時間あと", resume.resume_time(records(("2026-12-20", end("2026-12-20T20:00:00+09:00",
     [{"kind": "rate_limit", "text": "limit"}])))), U(2026, 12, 20, 16, 0))
case("壊れた行と記録の外の行は飛ばす", resume.resume_time(records(("2026-12-20", end("2026-12-20T20:05:29+09:00", [LIM])),
     ("2026-12-20", "{壊れた"), ("2026-12-20", {"note": "記録ではない"}))), U(2026, 12, 20, 15, 20))
case("記録がない", resume.resume_time(tempfile.mkdtemp()), None)

print("\n".join(ng))
print(f"{ok + len(ng)}件中 {ok}件が想定どおり")
sys.exit(1 if ng else 0)
