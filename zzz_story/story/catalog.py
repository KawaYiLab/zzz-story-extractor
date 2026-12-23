"""Resolve a scene's title, synopsis and replay entry without conflating their IDs."""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from ..clean import catalog_text, clean_text
from ..sources.tables import Perform, Quest, Replay
from ..textmap import TextMap
from .model import SceneKey

_LOCAL = re.compile(r"(?:Main_)?([A-Za-z]+)_(Chapter\d+)_(\w*?\d)[FM]?\.asset")
_FULL_ID = re.compile(r"[1-9][0-9]{6,}")
_INTRO_ASSET = re.compile(r"[A-Za-z]+_([A-Za-z]+)_(?:\w+_)?(\d+)\.asset")
_PLACEHOLDER = re.compile(r"跳过|占位|黑屏|刷怪|\bTL\b|gal", re.IGNORECASE)
_CJK = re.compile(r"[\u4e00-\u9fff]")


def _resolve(text_map: TextMap, key: str) -> str:
    raw = text_map.get(key) if key else ""
    return catalog_text(raw).strip() if raw else ""


def _unique(index: dict, key, value) -> None:
    # A contradiction is permanent. Neither input order nor a fallback
    # should pick a side when multiple assets disagree.
    if index.setdefault(key, value) != value:
        index[key] = None


@dataclass(frozen=True, slots=True)
class Caption:
    key: str
    text: str
    variants: dict[str, str] | None


def _caption(text_map: TextMap, key: str, *, title: bool = False) -> Caption | None:
    raw = text_map.get(key) if key else ""
    if not raw:
        return None
    if title:
        # Remove only an actual enclosing pair. A closing quote may be part
        # of the title, as in 意料之外的「医生」. Unwrap before rendering M/F.
        raw = raw.strip()
        if raw.startswith("「") and raw.endswith("」") and raw.count("「") == 1:
            raw = raw[1:-1]
    value = catalog_text(raw).strip()
    if not value or (title and value.casefold() in {"gal", "『gal』"}):
        return None
    return Caption(key, value, clean_text(raw).variants)


@dataclass(slots=True)
class SceneText:
    local: dict[SceneKey, Caption | None] = field(default_factory=dict)
    by_id: dict[str, Caption | None] = field(default_factory=dict)
    # Equal numeric IDs from Main/Side or another chapter can coexist.
    intros: dict[tuple[str, str], dict[str, Caption | None]] = field(default_factory=dict)
    scoped_ids: set[str] = field(default_factory=set)

    def title(self, key: SceneKey) -> Caption | None:
        if key in self.local:
            return self.local[key]
        if key.family == "GalGame" and _FULL_ID.fullmatch(key.scene) and key.scene not in self.scoped_ids:
            return self.by_id.get(key.scene)
        return None

    def lookup(self, chapter: str, family: str, scene: str) -> str | None:
        caption = self.title(SceneKey(chapter, family, scene))
        return caption.text if caption else None

    def intro(self, row: dict) -> Caption | None:
        candidates = self.intros.get((row["family"], row["scene"]), {})
        hits = [v for prefix, v in candidates.items() if row["source_key"].startswith(prefix)]
        return hits[0] if len(hits) == 1 else None

    def attach_intros(self, records: list[dict]) -> set[str]:
        used = set()
        for record in records:
            if intro := self.intro(record):
                record["scene_intro"] = intro.text
                used.add(intro.key)
        return used


def scene_text(performances: Iterable[Perform], text_map: TextMap) -> SceneText:
    result = SceneText()
    for row in performances:
        title = _caption(text_map, row.title_key, title=True)
        if title and row.id:
            _unique(result.by_id, row.id, title)
        for asset in (row.asset, row.alternate_asset):
            if match := _LOCAL.fullmatch(asset.rsplit("/", 1)[-1]):
                family, chapter, scene = match.groups()
                if title:
                    _unique(result.local, SceneKey(chapter, family, scene), title)
                if title and scene == row.id:
                    result.scoped_ids.add(scene)

        intro = _caption(text_map, row.intro_key)
        if not intro or len(_CJK.findall(intro.text)) < 4 or _PLACEHOLDER.search(intro.text):
            continue
        name = row.asset.rsplit("/", 1)[-1]
        if match := _INTRO_ASSET.fullmatch(name):
            by_prefix = result.intros.setdefault(match.groups(), {})
            _unique(by_prefix, name.removesuffix(".asset") + "_", intro)

    # Use declared field priority even when the TextMap is shuffled.
    for prefix in ("Title_", "Quest_VHSPerformName_"):
        for key in text_map.keys():
            if key.startswith(prefix) and (title := _caption(text_map, key, title=True)):
                result.by_id.setdefault(key.removeprefix(prefix), title)
    return result


@dataclass(slots=True)
class Archive:
    order: dict[str, tuple[int, int]]
    names: dict[int, str]
    entries: dict[str, Replay]

    @classmethod
    def build(cls, replays: list[Replay], quests: Mapping[int, Quest], text_map: TextMap) -> "Archive":
        names = {q.id: name for q in quests.values() if (name := _resolve(text_map, q.name_key))}
        order = {}
        for replay in replays:
            # This legacy association is usable only if the quest is named.
            # Newer archive IDs can identify the scene itself.
            quest_id = replay.id // 100
            order[replay.scene] = replay.position, quest_id if quest_id in names else 0
        return cls(order, names, {r.scene: r for r in replays})
