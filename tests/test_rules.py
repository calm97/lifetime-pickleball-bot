import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from bot.rules import Session, plan_day, rules_from_config

TZ = ZoneInfo("America/New_York")
CFG = json.loads((Path(__file__).parent.parent / "config.example.json").read_text())
RULES = rules_from_config(CFG)
MON = datetime(2026, 12, 14, tzinfo=TZ)  # a Monday
SAT = datetime(2026, 12, 19, tzinfo=TZ)


def s(name, day, hh, mm, minutes=90):
    start = day.replace(hour=hh, minute=mm)
    return Session(f"{day:%a}-{hh}{mm}-{name}", name, start, start + timedelta(minutes=minutes))


def names(plan):
    return [(p.name, p.start.strftime("%H:%M")) for p, _ in plan]


class PlanDay(unittest.TestCase):
    def test_priority_375_over_drilling_when_overlapping(self):
        plan = plan_day([s("BYOP Drilling", MON, 7, 30, 60), s("Open Play 3.75+", MON, 8, 0)], RULES, 2)
        self.assertEqual(names(plan), [("Open Play 3.75+", "08:00")])

    def test_drilling_over_35_when_overlapping(self):
        plan = plan_day([s("Open Play 3.5", MON, 7, 0), s("BYOP Drilling", MON, 7, 30, 60)], RULES, 2)
        self.assertEqual(names(plan), [("BYOP Drilling", "07:30")])

    def test_max_two_per_day_keeps_highest_priority(self):
        sessions = [
            s("Open Play 3.5", MON, 6, 0, 60),
            s("BYOP Drilling", MON, 7, 30, 30),
            s("Open Play 3.75+", MON, 9, 0),
            s("Open Play 3.75+", MON, 18, 0),
        ]
        self.assertEqual(names(plan_day(sessions, RULES, 2)), [("Open Play 3.75+", "09:00"), ("Open Play 3.75+", "18:00")])

    def test_time_windows_for_375_and_35(self):
        sessions = [
            s("Open Play 3.75+", MON, 10, 59, 30),  # before 11 -> yes
            s("Open Play 3.75+", MON, 11, 0, 30),   # 11:00 not before 11 -> no
            s("Open Play 3.75+", MON, 16, 30, 30),  # afternoon -> no
            s("Open Play 3.5", MON, 17, 0, 30),     # 5:00 PM counts (pending his confirmation)
        ]
        self.assertEqual(names(plan_day(sessions, RULES, 5)), [("Open Play 3.75+", "10:59"), ("Open Play 3.5", "17:00")])

    def test_weekend_any_time_for_375_and_35(self):
        # Midday on a weekend is allowed (weekdays it isn't).
        sessions = [s("Open Play 3.75+", SAT, 13, 0), s("Open Play 3.5", SAT, 15, 0)]
        self.assertEqual(names(plan_day(sessions, RULES, 2)), [("Open Play 3.75+", "13:00"), ("Open Play 3.5", "15:00")])

    def test_weekend_priority_and_limit(self):
        sessions = [s("Open Play 3.75+", SAT, 9, 0), s("Open Play 3.5", SAT, 18, 0), s("BYOP Drilling", SAT, 8, 0, 60)]
        self.assertEqual(names(plan_day(sessions, RULES, 2)), [("Open Play 3.75+", "09:00"), ("BYOP Drilling", "08:00")])

    def test_weekday_midday_still_skipped(self):
        self.assertEqual(plan_day([s("Open Play 3.75+", MON, 13, 0), s("Open Play 3.5", MON, 14, 0)], RULES, 2), [])

    def test_drilling_only_at_730_or_8(self):
        self.assertEqual(plan_day([s("BYOP Drilling", MON, 9, 0, 60)], RULES, 2), [])

    def test_35_pattern_does_not_grab_375(self):
        plan = plan_day([s("Open Play 3.75+", MON, 9, 0)], RULES, 2)
        self.assertEqual(plan[0][1].category, "3.75+")

    def test_already_held_counts_and_blocks_overlap(self):
        held = [s("Open Play 3.5", MON, 8, 0)]  # he booked this himself
        sessions = [s("Open Play 3.75+", MON, 8, 30), s("Open Play 3.75+", MON, 18, 0), s("Open Play 3.75+", MON, 19, 30)]
        self.assertEqual(names(plan_day(sessions, RULES, 2, held)), [("Open Play 3.75+", "18:00")])

    def test_unrelated_sessions_ignored(self):
        self.assertEqual(plan_day([s("Open Play 4.0+", MON, 9, 0), s("Clinic", MON, 18, 0)], RULES, 2), [])


if __name__ == "__main__":
    unittest.main()
