"""Typed inputs to story assembly. JSON dictionaries start at the format-1 boundary."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import NamedTuple

from ..keys import ParsedKey


class SceneKey(NamedTuple):
    chapter: str
    family: str
    scene: str

    @classmethod
    def from_key(cls, parsed: ParsedKey) -> SceneKey:
        return cls(parsed.chapter_token, parsed.family, parsed.scene)

    @classmethod
    def from_record(cls, row: dict) -> SceneKey:
        return cls(row["chapter"], row["family"], row["scene"])


@dataclass(frozen=True, slots=True)
class Dialogue:
    parsed: ParsedKey
    text: str
    raw: str
    variants: dict[str, str] | None
    side: str | None
    speaker: str | None


@dataclass(slots=True)
class Candidates:
    parsed: list[ParsedKey]
    main: dict[str, str | None]
    audit_keys: list[str]


@dataclass(slots=True)
class Draft:
    lines: list[Dialogue] = field(default_factory=list)
    supplements: list[dict] = field(default_factory=list)
    names: dict[SceneKey, list[str]] = field(default_factory=dict)
    chapter_names: dict[tuple[str, str], list[str]] = field(default_factory=dict)


@dataclass
class ExtractStats:
    selected_keys: int = 0
    line_keys: int = 0
    name_keys: int = 0
    missing_text: int = 0
    missing_examples: list[str] = field(default_factory=list)
    total_lines: int = 0
    speaker_lines: int = 0
    voice_linked: int = 0
    voice_speaker: int = 0
    scene_fallback: int = 0
    scene_alias: int = 0
    speaker_null: int = 0
    options_count: int = 0
    deduped: int = 0
    branch_filtered: int = 0
    gender_pair_filtered: int = 0
    by_family: dict[str, int] = field(default_factory=dict)
    by_chapter: dict[str, int] = field(default_factory=dict)
    supplement_lines: int = 0
    raw_text_omitted: int = 0
    speaker_stats: dict = field(default_factory=dict)

    def summarize(self, records: list[dict], supplement: list[dict]) -> None:
        self.total_lines = len(records)
        self.voice_linked = sum(row["has_voice"] for row in records)
        self.voice_speaker = sum(row["has_voice"] and bool(row["speaker"]) for row in records)
        self.raw_text_omitted = sum(1 for record in records if record["raw_text"] is None)
        self.speaker_lines = sum(1 for record in records if record["speaker"])
        self.speaker_null = self.total_lines - self.speaker_lines
        self.supplement_lines = len(supplement)
        self.by_family = dict(Counter(row["family"] for row in records))
        # Different chapter tokens can share a translated title.
        self.by_chapter = dict(Counter(row["chapter"] for row in records))
