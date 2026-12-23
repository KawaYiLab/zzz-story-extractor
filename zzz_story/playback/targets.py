"""Resolve literal action arguments against Perform/Ongoing registries and published lines."""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import chain

from ..clean import catalog_text
from ..sources.playback_tables import GameplayTables
from ..story.model import SceneKey
from ..story.video import resource
from ..textmap import TextMap
from .older_catalog import catalog_chapter
from .script import Action

# Field order within a node is not playback order. Only a configured list
# represents an ordered sequence, and a single ID is not a prefix for it.
CALL_FIELDS = {
    "StartGal": ("PerformId", "PerformList"),
    "GalCutsceneComic_Play": ("PerformId", "PerformIds"),
    "StartChatNew": ("ChatId",),
    "StartChat": ("ChatID",),
    "StartChatPlus": ("ChatPerformID",),
    "Bubble_Play": ("PerformID",),
    "PlayBubbleGroup": ("BubbleGroupList",),
    "PerformChat": ("PerformId",),
    "CommonPerform": ("PerformIDs",),
    "PlayParallelTimeLine": ("TimelineDataKey",),
    "StartOngoing": ("OngoingGroupID",),
    "ShowOngoing": ("OngoingId",),
}
_ONGOING = {"StartOngoing", "ShowOngoing"}
_TL_VARIANT = re.compile(r"^(TL_C\d+_(?:ChatPlus_)?\d+)[BG]$")
KIND_NAMES = {1: "GalGame", 2: "Comic", 3: "Chat", 4: "Bubble", 5: "Video", 6: "Timeline", 11: "ChatPlus"}


def action_targets(action: Action) -> tuple[list[str], str | None]:
    """Do not interpret an input's fallback literal if it is wired to a calculation."""
    fields = CALL_FIELDS.get(action.kind)
    if not fields:
        return [], None
    supplied = set()
    for name in fields:
        pins = [p for p in action.inputs if p.name == name]
        if len(pins) > 1 or any(p.link for p in pins):
            return [], "dynamic_input"
        value = action.literal(name)
        if value is None:
            continue
        if action.kind == "PlayParallelTimeLine":
            if not isinstance(value, str) or not value.strip():
                return [], "invalid_resource"
            return [f"timeline:{value}"], None
        if action.kind == "PlayBubbleGroup":
            if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
                return [], "invalid_list"
            value = [item.get("id") for item in value]
        values = value if isinstance(value, list) else [value]
        if any(type(v) is not int or v < 0 for v in values):
            return [], "invalid_id"
        if any(values):
            if not all(values):
                return [], "invalid_list"
            supplied.add(tuple(values))
    if len(supplied) != 1:
        return [], "conflicting_ids" if supplied else "no_static_id"
    prefix = "ongoing" if action.kind in _ONGOING else "perform"
    return [f"{prefix}:{key}" for key in supplied.pop()], None


@dataclass(slots=True)
class LineIndex:
    assets: dict[str, list[dict]] = field(default_factory=lambda: defaultdict(list))
    sources: dict[str, list[dict]] = field(default_factory=lambda: defaultdict(list))
    comics: dict[str, list[tuple[float, dict]]] = field(default_factory=lambda: defaultdict(list))
    videos: dict[str, list[dict]] = field(default_factory=lambda: defaultdict(list))

    @classmethod
    def build(cls, story: list[dict], supplement: list[dict], extra: list[dict] = ()) -> LineIndex:
        result = cls()
        for row in chain(story, extra):
            result.sources[row["source_key"]].append(row)
            perform = row.get("perform") or {}
            timeline = row.get("timeline") or {}
            if not perform.get("copy_of"):
                for path in perform.get("assets", ()):
                    result.assets[path].append(row)
            if not timeline.get("copy_of"):
                for path in timeline.get("timelines", ()):
                    result.assets[path].append(row)
            if row["source_key"].startswith("TL_"):
                # This exact stem covers timeline subtitles that have no
                # ChatPlus clip links. Never match an arbitrary numeric ID.
                result.assets[row["source_key"].rsplit("_", 1)[0]].append(row)

        for row in supplement:
            if video := row.get("video"):
                result.videos[video["resource"]].append(row)
            for item in row.get("comic_context", ()):
                if item.get("asset") and item.get("marker_time") is not None:
                    result.comics[item["asset"]].append((item["marker_time"], row))
        return result

    def resolve_media(
        self,
        tokens: set[str],
        tables: GameplayTables,
        text: TextMap,
        story: list[dict],
        *,
        legacy_catalog: bool = False,
    ) -> dict[str, dict]:
        """Keep registry evidence for main text that has no indexed caller.

        Use the exact same asset and text-key joins as for a real call.
        A matching scene number alone does not establish a binding.
        """
        media = {key: self.resolve(key, tables, text) for key in sorted(tokens)}
        missing = unreferenced_lines(story, media)
        bound = {line for m in media.values() for line in m["lines"]} if legacy_catalog else set()
        if not missing and not legacy_catalog:
            return media
        for family, registry in (("perform", tables.perform), ("ongoing", tables.ongoing)):
            for key in sorted(registry):
                token = f"{family}:{key}"
                if token in tokens:
                    continue
                item = self.resolve(token, tables, text)
                if not missing.isdisjoint(item["lines"]):
                    media[token] = {**item, "registry_only": True}
                elif legacy_catalog and (chapter := catalog_chapter(item)) and not bound.issuperset(item["lines"]):
                    media[token] = {**item, "registry_only": True, "catalog_chapter": chapter}
        return media

    def resolve(self, token: str, tables: GameplayTables, text: TextMap) -> dict:
        family, identifier = token.split(":", 1)
        key = None if family == "timeline" else int(identifier)
        entry = {"id": token, "kind": "Unknown", "status": "missing_config", "lines": [], "scenes": []}
        lines = []
        if family == "timeline":
            entry.update(kind="Timeline", resource=identifier, binding="timeline_key")
            lines.extend(self.assets.get(identifier, ()))
            if match := _TL_VARIANT.fullmatch(identifier):
                lines.extend(self.assets.get(match[1], ()))
        elif family == "ongoing":
            entry["kind"] = "Ongoing"
            if key not in tables.ongoing:
                return entry
            entry["source_keys"] = tables.ongoing[key]
            if key in tables.ongoing_positions:
                entry["tip_positions"] = tables.ongoing_positions[key]
            for source in tables.ongoing[key]:
                lines.extend(self.sources.get(source, ()))
            entry["binding"] = "ongoing_text_key"
        elif family == "perform":
            spec = tables.perform.get(key)
            if not spec:
                return entry
            entry.update(
                kind=KIND_NAMES.get(spec.kind, "Other"),
                type_id=spec.kind,
                assets={"M": spec.wise, "F": spec.belle},
                title_key=spec.title_key,
            )
            if spec.title_key and (title := catalog_text(text.get(spec.title_key))):
                if title.strip("「」『』").casefold() != "gal":
                    entry["title"] = title
            paths = list(dict.fromkeys(path for path in (spec.wise, spec.belle) if path))
            if spec.kind == 2:
                bubbles = [item for path in paths for item in self.comics.get(path, ())]
                lines = [row for _, row in sorted(bubbles, key=lambda item: (item[0], item[1]["order"]))]
                entry["binding"] = "comic_marker"
            elif spec.kind == 5:
                for stem in dict.fromkeys(resource(p) for p in paths):
                    if stem:
                        lines.extend(
                            r for r in self.videos.get(stem, ()) if identifier in r["video"]["perform_ids"]
                        )
                entry["binding"] = "video_resource"
            else:
                for path in paths:
                    lines.extend(self.assets.get(path, ()))
                    if spec.kind in {6, 11} and (match := _TL_VARIANT.fullmatch(path)):
                        lines.extend(self.assets.get(match[1], ()))
                entry["binding"] = "timeline_resource" if spec.kind in {6, 11} else "perform_asset"
        else:
            raise ValueError(f"unknown performance reference {token}")
        # Deduplication is confined to multiple ways of locating one text
        # in one call. Two calls to the same asset remain separate events.
        if entry["kind"] not in {"Comic", "Ongoing"}:
            lines.sort(key=lambda row: row["order"])
        entry["lines"] = list(dict.fromkeys(row["line_id"] for row in lines))
        entry["scenes"] = [
            s._asdict()
            for s in dict.fromkeys(
                SceneKey.from_record(r) for r in lines if r["family"] not in {"Comic", "CS"} and "domain" not in r
            )
        ]
        legacy = dict.fromkeys(SceneKey.from_record(r) for r in lines if r.get("domain") == "legacy")
        if legacy:
            entry["legacy_scenes"] = [s._asdict() for s in legacy]
            entry["legacy_lines"] = list(dict.fromkeys(r["line_id"] for r in lines if r.get("domain") == "legacy"))
        entry["status"] = "linked" if lines else "no_indexed_text"
        return entry


def unreferenced_lines(story: list[dict], media: dict[str, dict]) -> set[str]:
    ids = {r["line_id"] for r in story}
    for item in media.values():
        if not item.get("registry_only"):
            ids.difference_update(item["lines"])
    return ids
