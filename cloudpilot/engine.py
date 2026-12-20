"""Deterministic traffic simulation and staged release policy."""

from collections import deque
from dataclasses import asdict, dataclass
from math import sin
from typing import Literal

WEIGHTS = (10, 50, 100)
WINDOW = 6
MAX_ERROR = 0.05
MIN_SAMPLES = 50
Scenario = Literal["healthy", "faulty"]


@dataclass
class Release:
    version: str
    scenario: Scenario
    started: int
    status: str = "Analyzing"
    stage: int = 0
    elapsed: int = 0
    requests: int = 0
    errors: int = 0
    finished: int | None = None

    @property
    def weight(self):
        return WEIGHTS[self.stage]

    def summary(self):
        return {**asdict(self), "weight": self.weight}


class Lab:
    def __init__(self, now: int):
        self.stable = "v1.0.0"
        self.sequence = 0
        self.active: Release | None = None
        self.history = deque(maxlen=50)
        self.events = deque(maxlen=100)
        self.samples = deque(maxlen=60)
        self.event(now - 60, "Ready", f"{self.stable} serving all traffic")
        # Fill the chart with the same synthetic baseline used between releases.
        for second in range(now - 59, now + 1):
            self.tick(second)

    def event(self, at, kind, message):
        self.events.appendleft(dict(at=at, kind=kind, message=message))

    def start(self, scenario: Scenario, now: int):
        if self.active:
            raise ValueError("A release is already running.")
        self.sequence += 1
        self.active = Release(f"v1.0.{self.sequence}", scenario, now)
        self.event(now, "Started", f"{self.active.version} receiving 10% of traffic")

    def finish(self, status: str, now: int):
        release = self.active
        if not release:
            raise ValueError("There is no active release.")
        release.status = status
        release.finished = now
        if status == "Promoted":
            self.stable = release.version
            message = f"{self.stable} promoted to stable"
        elif status == "Rolled back":
            rate = release.errors / release.requests
            message = f"{release.version} hit {rate:.1%} errors. Restored {self.stable}"
        else:
            message = f"{release.version} stopped. Restored {self.stable}"
        self.event(now, status, message)
        self.history.appendleft(release.summary())
        self.active = None

    def tick(self, now: int):
        # One synthetic second. A faulty release fails only under higher load.
        total = int(155 + 24 * sin(now / 4) + 15 * sin(now / 1.8) + 8 * sin(now * 3))
        release = self.active
        canary = round(total * release.weight / 100) if release else 0
        faulty = release and release.scenario == "faulty" and release.weight >= 50
        errors = round(canary * 0.25) if faulty else 0
        sample = dict(at=now, stable=total - canary, canary=canary, errors=errors)
        self.samples.append(sample)
        if release:
            release.elapsed += 1
            release.requests += canary
            release.errors += errors
            if release.elapsed >= WINDOW and release.requests >= MIN_SAMPLES:
                if release.errors / release.requests > MAX_ERROR:
                    self.finish("Rolled back", now)
                elif release.stage == len(WEIGHTS) - 1:
                    self.finish("Promoted", now)
                else:
                    release.stage += 1
                    release.elapsed = release.requests = release.errors = 0
                    self.event(now, "Advanced",
                               f"{release.version} passed checks. Traffic raised to {release.weight}%")
        return sample

    def snapshot(self):
        return {
            "stable": self.stable,
            "next": f"v1.0.{self.sequence + 1}",
            "active": self.active.summary() if self.active else None,
            "history": list(self.history),
            "events": list(self.events),
            "samples": list(self.samples),
            "policy": dict(weights=WEIGHTS, seconds=WINDOW,
                           max_error=MAX_ERROR, min_samples=MIN_SAMPLES),
        }
