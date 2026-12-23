"""Suppress Timeline mirrors only within the scope that supplied their evidence."""

from collections import defaultdict
from collections.abc import Callable

from ..clean import CleanedText
from ..keys import parse_key
from ..speakers import SpeakerIndex
from ..textmap import TextMap
from .model import Candidates, SceneKey


def timeline_mirrors(
    keys: Candidates,
    text_map: TextMap,
    speakers: SpeakerIndex,
    clean: Callable[[str, str], CleanedText],
) -> set[str]:
    def forms(key: str) -> set[str]:
        raw = text_map.get(key)
        return {s for side in ("M", "F") if raw and (s := clean(raw, side).text.strip())}

    # The same line may have a TextMap entry and a linked Timeline subtitle.
    skipped: set[str] = set()
    linked: dict[SceneKey, set[str]] = defaultdict(set)
    for key in keys.main:
        if key.startswith("TL_"):
            continue
        info = speakers.lookup(key)
        if info and info.timeline and (tl_key := info.timeline.get("text_key")):
            skipped.add(tl_key)
            if parsed := parse_key(tl_key):
                linked[SceneKey.from_key(parsed)].update(forms(key), forms(tl_key))

    chapters: dict[str, set[str]] = defaultdict(set)
    cutscenes: set[str] = set()
    for parsed in keys.parsed:
        if parsed.key.startswith("TL_") or parsed.kind != "line":
            continue
        if parsed.family == "CS":
            cutscenes.update(s for s in forms(parsed.key) if len(s) >= 8)
        elif parsed.key in keys.main:
            chapters[parsed.chapter_token].update(forms(parsed.key))

    # A short reply like 嗯 may be repeated intentionally. Suppress it only
    # in scenes where at least half of the longer lines already match.
    timeline = [p for p in keys.parsed if p.key.startswith("TL_") and p.key not in skipped]
    totals: dict[SceneKey, int] = defaultdict(int)
    matches: dict[SceneKey, int] = defaultdict(int)
    for parsed in timeline:
        values = forms(parsed.key)
        if parsed.kind == "line" and any(len(s) >= 6 for s in values):
            scene = SceneKey.from_key(parsed)
            totals[scene] += 1
            if values.intersection(chapters[scene.chapter]):
                matches[scene] += 1

    for parsed in timeline:
        scene = SceneKey.from_key(parsed)
        values = forms(parsed.key)
        mirrored = matches[scene] >= 2 and 2 * matches[scene] >= totals[scene]
        if (
            values.intersection(linked[scene])
            or values.intersection(cutscenes)
            or any(len(s) >= 6 or mirrored for s in values.intersection(chapters[scene.chapter]))
        ):
            skipped.add(parsed.key)
    return skipped
