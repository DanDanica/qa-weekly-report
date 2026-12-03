"""Plain data shapes shared by every source and the renderer.

A source (GitHub, ESS, and later other tools) returns, for each person, a list
of Section objects. The renderer only knows about Sections, so adding a new
tool never changes the renderer.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass
class Item:
    text: str
    url: str | None = None
    heading: bool = False            # a group label such as "Issues opened (3)"


@dataclass
class Section:
    source: str                      # "github", "ess", ...
    title: str                       # project name, or the tool name
    metrics: dict = field(default_factory=dict)   # label -> number, in display order
    items: list = field(default_factory=list)     # list[Item]
    note: str = ""                   # shown as-is, e.g. "No ESS export found"
    daily: dict = field(default_factory=dict)   # date -> {metric: count}, for day-by-day views

    def has_activity(self):
        return any(v for v in self.metrics.values()) or bool(self.items)


@dataclass
class Window:
    start: datetime                  # timezone-aware, inclusive
    end: datetime                    # timezone-aware, exclusive

    @property
    def last_day(self):
        return (self.end - timedelta(seconds=1)).date()

    @property
    def friday(self):
        return (self.start + timedelta(days=4)).date()

    @property
    def label(self):
        s, e = self.start.date(), self.friday      # a week always reads Monday to Friday
        return f"{s:%b} {s.day}, {s.year} to {e:%b} {e.day}, {e.year}"
