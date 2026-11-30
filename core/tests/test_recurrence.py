"""Expansion of repeating events: wall clock in the user's zone, no drift, windows, exceptions."""
from datetime import datetime, timedelta

import pytest

from app import recurrence as rec

WAW = "Europe/Warsaw"


def utc(*a):
    return datetime(*a)  # naive UTC, like the database


def starts(found):
    return [s for s, _ in found]


def test_weekly_keeps_the_wall_clock_across_daylight_saving_time():
    # Wednesday 18:00 in Warsaw: CEST (UTC+2) before 2026-10-25, CET (UTC+1) after
    anchor = utc(2026, 10, 14, 16, 0)
    found = rec.expand(anchor, anchor + timedelta(hours=1), False, "weekly", WAW, utc(2026, 10, 1), utc(2026, 11, 10))
    assert starts(found) == [utc(2026, 10, 14, 16), utc(2026, 10, 21, 16), utc(2026, 10, 28, 17), utc(2026, 11, 4, 17)]
    assert all(e - s == timedelta(hours=1) for s, e in found)  # the length is kept


def test_daily_and_the_window_is_half_open():
    anchor = utc(2026, 11, 1, 7, 0)
    found = rec.expand(anchor, None, False, "daily", WAW, utc(2026, 11, 3, 7, 0), utc(2026, 11, 6, 7, 0))
    # 08:00 Warsaw = 07:00 UTC: the 3rd is inside (lo inclusive for a point), the 6th is out (hi exclusive)
    assert starts(found) == [utc(2026, 11, 3, 7), utc(2026, 11, 4, 7), utc(2026, 11, 5, 7)]


def test_nothing_before_the_anchor():
    anchor = utc(2026, 11, 10, 7, 0)
    assert starts(rec.expand(anchor, None, False, "daily", WAW, utc(2026, 11, 1), utc(2026, 11, 12))) == [utc(2026, 11, 10, 7), utc(2026, 11, 11, 7)]


def test_monthly_on_the_31st_comes_back_after_a_short_month():
    anchor = utc(2026, 1, 31, 9, 0)  # 10:00 Warsaw (winter)
    found = rec.expand(anchor, None, False, "monthly", WAW, utc(2026, 1, 1), utc(2026, 6, 1))
    days = [(s.month, s.day) for s in starts(found)]
    assert days == [(1, 31), (2, 28), (3, 31), (4, 30), (5, 31)]  # never "28 from now on"


def test_yearly_on_feb_29_clips_in_other_years_and_returns_in_leap_years():
    anchor = utc(2024, 2, 29, 9, 0)
    found = rec.expand(anchor, None, False, "yearly", WAW, utc(2024, 1, 1), utc(2029, 1, 1))
    assert [(s.year, s.month, s.day) for s in starts(found)] == [(2024, 2, 29), (2025, 2, 28), (2026, 2, 28), (2027, 2, 28), (2028, 2, 29)]


def test_weekdays_skip_the_weekend_and_the_anchor_always_counts():
    friday = utc(2026, 11, 27, 7, 0)  # a Friday
    found = rec.expand(friday, None, False, "weekdays", WAW, utc(2026, 11, 20), utc(2026, 12, 5))
    assert [s.strftime("%a %d") for s in starts(found)] == ["Fri 27", "Mon 30", "Tue 01", "Wed 02", "Thu 03", "Fri 04"]
    saturday = utc(2026, 11, 28, 7, 0)
    first = starts(rec.expand(saturday, None, False, "weekdays", WAW, utc(2026, 11, 20), utc(2026, 12, 3)))
    assert first[0] == saturday and first[1].strftime("%a") == "Mon"  # the anchor is kept even on a weekend


def test_exdates_are_skipped():
    anchor = utc(2026, 11, 2, 8)
    found = rec.expand(anchor, None, False, "weekly", WAW, utc(2026, 11, 1), utc(2026, 12, 1), exdates={utc(2026, 11, 9, 8)})
    assert [s.day for s in starts(found)] == [2, 16, 23, 30]  # the 9th is gone


def test_all_day_series_keep_their_length_in_days():
    # two-day all-day event: local midnight Warsaw (UTC+1 in winter) .. local midnight of the last day
    anchor, end = utc(2026, 11, 1, 23), utc(2026, 11, 2, 23)  # 2 Nov and 3 Nov local
    found = rec.expand(anchor, end, True, "weekly", WAW, utc(2026, 11, 1), utc(2026, 11, 20))
    assert found[0] == (utc(2026, 11, 1, 23), utc(2026, 11, 2, 23))
    assert found[1] == (utc(2026, 11, 8, 23), utc(2026, 11, 9, 23))


def test_a_long_event_that_began_before_the_window_still_overlaps_it():
    anchor = utc(2026, 11, 2, 8)
    found = rec.expand(anchor, anchor + timedelta(days=3), False, "weekly", WAW, utc(2026, 11, 10, 12), utc(2026, 11, 11))
    assert starts(found) == [utc(2026, 11, 9, 8)]  # started the 9th, lasts until the 12th


def test_far_past_anchor_is_cheap_and_correct():
    anchor = utc(2020, 3, 5, 8)
    found = rec.expand(anchor, None, False, "monthly", WAW, utc(2026, 11, 1), utc(2027, 1, 1))
    assert [(s.year, s.month, s.day) for s in starts(found)] == [(2026, 11, 5), (2026, 12, 5)]
    found = rec.expand(anchor, None, False, "weekly", WAW, utc(2026, 11, 1), utc(2026, 11, 15))
    assert [s.weekday() for s in starts(found)] == [anchor.weekday()] * 2 and len(found) == 2


def test_next_occurrence():
    anchor = utc(2026, 11, 2, 8)
    assert rec.next_occurrence(anchor, None, False, "weekly", WAW, utc(2026, 11, 10))[0] == utc(2026, 11, 16, 8)
    assert rec.next_occurrence(anchor, None, False, "weekly", WAW, utc(2026, 11, 2, 8))[0] == anchor  # a point at `now` is not over yet
    only = {utc(2026, 11, 16, 8)}
    assert rec.next_occurrence(anchor, None, False, "weekly", WAW, utc(2026, 11, 10), exdates=only)[0] == utc(2026, 11, 23, 8)


def test_the_expansion_is_bounded():
    anchor = utc(2020, 1, 1, 8)
    assert len(rec.expand(anchor, None, False, "daily", WAW, utc(2020, 1, 1), utc(2040, 1, 1))) == rec.MAX_OCCURRENCES


def test_unknown_rule_is_an_error():
    with pytest.raises(ValueError):
        rec.expand(utc(2026, 1, 1), None, False, "fortnightly", WAW, utc(2026, 1, 1), utc(2026, 2, 1))
