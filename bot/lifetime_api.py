"""Talks to Life Time.

LifeTimeAPI is filled in AFTER the one-time mitmproxy capture shows the real
login / schedule / reserve / waitlist requests. Until then it raises.
FakeAPI lets the whole bot run end to end (--dry-run) without touching Life Time.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .rules import Session


class BookingResult:
    BOOKED = "booked"
    WAITLISTED = "waitlisted"
    NOT_OPEN_YET = "not_open_yet"  # retry
    FULL_NO_WAITLIST = "full_no_waitlist"
    FAILED = "failed"


@dataclass
class Attempt:
    result: str
    detail: str = ""


class LifeTimeAPI:
    """Real client. TODO after capture: fill in each method from the captured requests."""

    def __init__(self, username: str, password: str, club: str, tz: ZoneInfo):
        self.username = username
        self.password = password
        self.club = club
        self.tz = tz

    def login(self) -> None:
        raise NotImplementedError("Fill in from capture: login request")

    def list_sessions(self, day: date) -> list[Session]:
        raise NotImplementedError("Fill in from capture: pickleball schedule request")

    def my_reservations(self, day: date) -> list[Session]:
        raise NotImplementedError("Fill in from capture: my reservations request")

    def reserve(self, session: Session) -> Attempt:
        raise NotImplementedError("Fill in from capture: reserve request (+ waitlist fallback)")


class FakeAPI:
    """Pretend DUMBO schedule for testing. Booking 'opens' at the real window."""

    def __init__(self, tz: ZoneInfo, window: timedelta, now=datetime.now):
        self.tz = tz
        self.window = window
        self.now = now
        self.booked: dict[str, Session] = {}

    def login(self) -> None:
        pass

    def list_sessions(self, day: date) -> list[Session]:
        def s(name, hh, mm, minutes=90):
            start = datetime(day.year, day.month, day.day, hh, mm, tzinfo=self.tz)
            return Session(f"{day}-{hh:02d}{mm:02d}-{name}", name, start, start + timedelta(minutes=minutes))

        return [
            s("BYOP Drilling", 7, 30, 60),
            s("Open Play 3.75+", 8, 0),
            s("Open Play 3.5", 9, 0),
            s("Open Play 3.75+", 12, 0),
            s("Open Play 3.5", 17, 0),
            s("Open Play 3.75+", 18, 30),
        ]

    def my_reservations(self, day: date) -> list[Session]:
        return [s for s in self.booked.values() if s.start.date() == day]

    def reserve(self, session: Session) -> Attempt:
        if self.now(self.tz) < session.start - self.window:
            return Attempt(BookingResult.NOT_OPEN_YET)
        self.booked[session.id] = session
        return Attempt(BookingResult.BOOKED)
