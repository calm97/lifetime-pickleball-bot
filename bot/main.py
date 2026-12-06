"""The bot's main loop.

Every few minutes: fetch upcoming DUMBO pickleball sessions, decide which to
book (rules.py), and at the exact second each one opens, fire booking requests
until it is booked, waitlisted, or clearly failed.

Run:  python -m bot.main --config config.json            (real)
      python -m bot.main --config config.json --dry-run  (fake Life Time + log-only notifications)
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import time as time_mod
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from . import pause_server
from .lifetime_api import Attempt, BookingResult, FakeAPI, LifeTimeAPI
from .notify import Notifier
from .rules import Rule, Session, plan_day, rules_from_config

log = logging.getLogger("bot")


def fmt(s: Session) -> str:
    return f"{s.name} — {s.start:%a %b %-d, %-I:%M %p}"


class Bot:
    def __init__(self, cfg: dict, api, notifier: Notifier, state_dir: Path):
        self.cfg = cfg
        self.api = api
        self.notifier = notifier
        self.tz = ZoneInfo(cfg["timezone"])
        self.rules: list[Rule] = rules_from_config(cfg)
        self.window = timedelta(days=cfg["booking_window"]["days"], hours=cfg["booking_window"]["hours"])
        self.max_per_day = int(cfg["max_sessions_per_day"])
        self.min_lead = timedelta(hours=float(cfg.get("min_hours_before_start", 3)))
        self.prefire = timedelta(seconds=float(cfg.get("prefire_seconds", 2)))
        self.burst = timedelta(seconds=float(cfg.get("burst_seconds", 90)))
        self.retry_every = float(cfg.get("retry_every_seconds", 0.3))
        self.refresh_every = timedelta(minutes=float(cfg.get("refresh_minutes", 10)))
        n = cfg["notifications"]
        self.notify_each = n["mode"] in ("each", "both")
        self.notify_summary = n["mode"] in ("summary", "both")
        self.summary_at = datetime.strptime(n.get("summary_time", "21:00"), "%H:%M").time()

        state_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = state_dir / "state.json"
        self.pause = pause_server.PauseState(state_dir / "pause.json")
        self.state = self._load_state()
        self.plan: list[Session] = []
        self.last_refresh: datetime | None = None
        self.stopping = False

    # ---------- state ----------
    def _load_state(self) -> dict:
        if self.state_path.exists():
            return json.loads(self.state_path.read_text())
        return {"attempts": {}, "last_summary": None}

    def _save_state(self) -> None:
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.state, indent=2))
        tmp.replace(self.state_path)

    def _record(self, s: Session, attempt: Attempt) -> None:
        self.state["attempts"][s.id] = {
            "name": s.name,
            "start": s.start.isoformat(),
            "result": attempt.result,
            "detail": attempt.detail,
            "at": datetime.now(self.tz).isoformat(),
        }
        self._save_state()

    # ---------- planning ----------
    def now(self) -> datetime:
        return datetime.now(self.tz)

    def days_to_check(self, now: datetime) -> list[date]:
        last = (now + self.window + timedelta(hours=1)).date()
        d, out = now.date(), []
        while d <= last:
            out.append(d)
            d += timedelta(days=1)
        return out

    def refresh_plan(self) -> None:
        now = self.now()
        plan: list[Session] = []
        attempts = self.state["attempts"]
        for day in self.days_to_check(now):
            all_sessions = self.api.list_sessions(day)
            held = list(self.api.my_reservations(day))
            held_ids = {h.id for h in held}
            # Waitlist spots the bot took count toward the daily limit even if
            # Life Time doesn't list them under "my reservations".
            for s in all_sessions:
                if attempts.get(s.id, {}).get("result") == BookingResult.WAITLISTED and s.id not in held_ids:
                    held.append(s)
            # Already-tried and too-close sessions are removed BEFORE planning,
            # so they never use up one of the day's slots.
            candidates = [
                s for s in all_sessions
                if s.id not in attempts and s.start - now >= self.min_lead
            ]
            for s, _rule in plan_day(candidates, self.rules, self.max_per_day, held):
                plan.append(s)
        plan.sort(key=lambda s: s.start)
        self.plan = plan
        self.last_refresh = now
        log.info("Plan: %d session(s) to book: %s", len(plan), "; ".join(fmt(s) for s in plan) or "none")

    # ---------- booking ----------
    def book_at_open(self, s: Session) -> Attempt:
        open_at = s.start - self.window
        deadline = max(open_at, self.now()) + self.burst
        attempt = Attempt(BookingResult.FAILED, "never tried")
        while self.now() < deadline and not self.stopping:
            try:
                attempt = self.api.reserve(s)
            except Exception as e:  # network blip, expired login, etc. Keep trying until deadline.
                attempt = Attempt(BookingResult.FAILED, f"{type(e).__name__}: {e}")
                log.warning("Reserve error for %s: %s", fmt(s), attempt.detail)
                try:
                    self.api.login()
                except Exception as le:
                    log.warning("Re-login failed: %s", le)
            if attempt.result != BookingResult.NOT_OPEN_YET and attempt.result != BookingResult.FAILED:
                return attempt
            time_mod.sleep(self.retry_every)
        if attempt.result == BookingResult.NOT_OPEN_YET:
            attempt = Attempt(BookingResult.FAILED, "booking never opened during the retry window")
        return attempt

    def handle_result(self, s: Session, a: Attempt) -> None:
        self._record(s, a)
        log.info("%s -> %s %s", fmt(s), a.result, a.detail)
        if a.result == BookingResult.BOOKED:
            if self.notify_each:
                self.notifier.send("Booked", f"{fmt(s)}\nCancel at least 2h before if you can't make it.", tags="white_check_mark")
        elif a.result == BookingResult.WAITLISTED:
            if self.notify_each:
                self.notifier.send("Waitlisted", f"{fmt(s)}\nYou're on the waitlist.", tags="hourglass")
        else:
            # Problems always go out immediately, whatever the mode.
            self.notifier.send("Booking problem", f"{fmt(s)}\n{a.result}: {a.detail}", priority="high", tags="warning")

    # ---------- summary ----------
    def maybe_send_summary(self) -> None:
        if not self.notify_summary:
            return
        now = self.now()
        today = now.date().isoformat()
        if now.time() < self.summary_at or self.state.get("last_summary") == today:
            return
        since = now - timedelta(days=1)
        lines = []
        for a in self.state["attempts"].values():
            if datetime.fromisoformat(a["at"]) >= since:
                start = datetime.fromisoformat(a["start"])
                lines.append(f"{a['result'].upper()}: {a['name']} {start:%a %b %-d %-I:%M %p}")
        msg = "\n".join(sorted(lines)) or "Nothing new booked in the last 24h."
        if self.pause.is_paused():
            msg = "(Bot is PAUSED)\n" + msg
        self.notifier.send("Daily pickleball summary", msg, tags="calendar")
        self.state["last_summary"] = today
        self._save_state()

    # ---------- loop ----------
    def run(self) -> None:
        self.api.login()
        self.notifier.send("Pickleball bot started", "Watching Life Time DUMBO.", tags="robot")
        while not self.stopping:
            try:
                self.tick()
            except Exception as e:
                log.exception("Loop error")
                self.notifier.send("Bot error", f"{type(e).__name__}: {e}", priority="high", tags="warning")
                time_mod.sleep(60)

    def tick(self) -> None:
        self.maybe_send_summary()
        if self.pause.is_paused():
            time_mod.sleep(15)
            return
        now = self.now()
        if self.last_refresh is None or now - self.last_refresh >= self.refresh_every:
            self.refresh_plan()

        due = [s for s in self.plan if now >= s.start - self.window - self.prefire]
        for s in due:
            if self.stopping or self.pause.is_paused():
                return
            self.plan.remove(s)
            self.handle_result(s, self.book_at_open(s))
            self.last_refresh = None  # re-plan: a booking changes what else fits today

        nxt = min((s.start - self.window - self.prefire for s in self.plan), default=None)
        wait = 15.0
        if nxt is not None:
            wait = max(0.05, min(wait, (nxt - self.now()).total_seconds()))
        time_mod.sleep(wait)


def load_env(path: str | None) -> None:
    if not path or not Path(path).exists():
        return
    for line in Path(path).read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--config", required=True)
    p.add_argument("--env", default="/etc/lifetime-bot/secrets.env")
    p.add_argument("--state-dir", default="/var/lib/lifetime-bot")
    p.add_argument("--dry-run", action="store_true", help="fake Life Time, notifications only logged")
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = json.loads(Path(args.config).read_text())
    load_env(args.env)
    tz = ZoneInfo(cfg["timezone"])
    window = timedelta(days=cfg["booking_window"]["days"], hours=cfg["booking_window"]["hours"])

    if args.dry_run:
        api = FakeAPI(tz, window)
    else:
        api = LifeTimeAPI(os.environ["LT_USERNAME"], os.environ["LT_PASSWORD"], cfg["club"], tz)
    notifier = Notifier(cfg["notifications"]["ntfy_server"], os.environ.get("NTFY_TOPIC", "dry-run"), dry_run=args.dry_run)
    bot = Bot(cfg, api, notifier, Path(args.state_dir))

    def on_change(paused: bool) -> None:
        notifier.send("Bot paused" if paused else "Bot resumed", "From your Pause/Resume link.", tags="pause_button" if paused else "arrow_forward")
        if not paused:
            bot.last_refresh = None

    secret = os.environ.get("PAUSE_SECRET")
    if secret:
        pc = cfg.get("pause_page", {})
        pause_server.start(pc.get("host", "0.0.0.0"), int(pc.get("port", 8080)), secret, bot.pause, on_change)

    def stop(*_):
        bot.stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    bot.run()


if __name__ == "__main__":
    main()
