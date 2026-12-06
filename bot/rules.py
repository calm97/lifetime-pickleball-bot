"""Decides WHICH sessions to book. Pure logic: no network, no clock.

Given every pickleball session at the club for one day, returns the sessions
the bot should try to book, applying (in order):
  1. category match (name patterns from config)
  2. allowed days and start-time windows per category
  3. priority (lower number wins)
  4. no overlapping times
  5. max sessions per day
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time


@dataclass(frozen=True)
class Session:
    id: str
    name: str
    start: datetime  # timezone-aware, club local time
    end: datetime
    raw: dict = field(default_factory=dict, compare=False, hash=False)


@dataclass(frozen=True)
class Rule:
    category: str
    priority: int
    name_contains_all: tuple[str, ...]
    name_contains_none: tuple[str, ...]
    days: frozenset[int]  # 0=Mon ... 6=Sun
    exact_starts: tuple[time, ...]  # if set, start must equal one of these
    before: time | None  # start strictly before
    after: time | None  # start at or after (see after_inclusive)
    after_inclusive: bool

    def matches_name(self, name: str) -> bool:
        n = name.lower()
        return all(p.lower() in n for p in self.name_contains_all) and not any(
            p.lower() in n for p in self.name_contains_none
        )

    def allows_time(self, start: datetime) -> bool:
        if start.weekday() not in self.days:
            return False
        t = start.time().replace(second=0, microsecond=0)
        if self.exact_starts:
            return t in self.exact_starts
        if self.before is None and self.after is None:
            return True
        if self.before is not None and t < self.before:
            return True
        if self.after is not None:
            return t >= self.after if self.after_inclusive else t > self.after
        return False


DAY_NAMES = {"mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def _parse_time(s: str | None) -> time | None:
    if not s:
        return None
    h, m = s.split(":")
    return time(int(h), int(m))


def rules_from_config(cfg: dict) -> list[Rule]:
    rules = []
    for r in cfg["rules"]:
        rules.append(
            Rule(
                category=r["category"],
                priority=int(r["priority"]),
                name_contains_all=tuple(r.get("name_contains_all", [])),
                name_contains_none=tuple(r.get("name_contains_none", [])),
                days=frozenset(DAY_NAMES[d] for d in r["days"]),
                exact_starts=tuple(_parse_time(t) for t in r.get("exact_starts", [])),
                before=_parse_time(r.get("start_before")),
                after=_parse_time(r.get("start_after")),
                after_inclusive=bool(r.get("start_after_inclusive", True)),
            )
        )
    return sorted(rules, key=lambda r: r.priority)


def categorize(session: Session, rules: list[Rule]) -> Rule | None:
    """Highest-priority rule whose name pattern AND day/time both match; None if no rule wants it.

    A category can have several rules (e.g. weekday hours vs. weekend any time),
    so keep looking after a name match whose day/time doesn't fit. A session whose
    name matches a higher-priority category is never re-labelled as a lower one.
    """
    matched_priority = None
    for rule in rules:
        if not rule.matches_name(session.name):
            continue
        if matched_priority is not None and rule.priority != matched_priority:
            return None
        matched_priority = rule.priority
        if rule.allows_time(session.start):
            return rule
    return None


def overlaps(a: Session, b: Session) -> bool:
    return a.start < b.end and b.start < a.end


def plan_day(
    sessions: list[Session],
    rules: list[Rule],
    max_per_day: int,
    already_held: list[Session] = (),
) -> list[tuple[Session, Rule]]:
    """Choose sessions for one day.

    already_held: sessions already booked/waitlisted that day (by the bot or by
    him manually); they count toward the limit and block overlapping times.
    Returned list is in priority order, then start time.
    """
    candidates = []
    for s in sessions:
        rule = categorize(s, rules)
        if rule is not None:
            candidates.append((s, rule))
    candidates.sort(key=lambda sr: (sr[1].priority, sr[0].start))

    held_ids = {h.id for h in already_held}
    chosen: list[tuple[Session, Rule]] = []
    taken: list[Session] = list(already_held)
    for s, rule in candidates:
        if len(taken) >= max_per_day:
            break
        if s.id in held_ids:
            continue
        if any(overlaps(s, t) for t in taken):
            continue
        chosen.append((s, rule))
        taken.append(s)
    return chosen
