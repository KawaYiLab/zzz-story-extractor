"""Editorial chapter sections, kept independent of the underlying task graph."""

from __future__ import annotations

from dataclasses import dataclass

# Presentation groups only. A shared chapter title never establishes a trigger.
CHAPTER_GROUPS = (
    ("Chapter00", "Chapter000"),
    ("Chapter01", "Chapter010"),
    ("Chapter02",),
    ("Chapter025",),
    ("Chapter03", "Chapter030"),
    ("Chapter040", "Chapter04"),
    ("Chapter050", "Chapter05"),
    ("Chapter060", "Chapter06"),  # Chapter06 has no separate tape.
    ("Chapter070",),
)


@dataclass(frozen=True)
class Aside:
    title: str
    media: tuple[int | str, ...]
    kind: str = "alternative"


@dataclass(frozen=True)
class Section:
    title: str
    steps: tuple[int, ...]
    # Numbers are Perform IDs. Explicit names are used for other namespaces.
    sequence: tuple[int | str | Aside, ...]
    note: str = ""
    # Different paths can lead to a single task. They are not consecutive steps.
    joins_at: int | None = None
    # Editorial caption before a scene, independent of any script edge.
    scene_break: tuple[int | str, str] | None = None


def aside(title, *ids):
    return Aside(title, ids)


def unordered(title, *ids):
    return Aside(title, ids, "unordered")
