"""Stable catalog positions and public IDs. Archive order is not playback evidence."""

import bisect

from ..chapters import chapter_info
from ..keys import natural_scene_key
from ..narrative import annotate_local_order

# Deterministic per-chapter block order.  GalGame (S2+) and MainChat (S1)
# carry the main story; the rest is supplementary dialogue.  Cross-family
# chronology does not exist in the public data, so families are not
# interleaved on purpose.
FAMILY_ORDER = {
    "GalGame": 0,
    "MainChat": 1,
    "Chat": 2,
    "ChatAudio": 3,
    "ChatPlus": 4,
    "Timeline": 5,
    "BubbleStory": 6,
    "Bubble": 7,
    "OngoingLevel": 8,
    "OngoingMainCity": 9,
    "Ongoing": 10,
    "OngoingAntique": 11,
}


def _galgame_scene_positions(scenes: list[str], scene_order: dict[str, tuple[int, int]]) -> dict[str, float]:
    """List scenes deterministically using the replay archive table.

    Scenes missing from the archive (prologue, unreplayable fights) keep
    their numeric order and are slotted between their archived neighbours.
    """
    archived = sorted((scene_order[scene][0], scene) for scene in scenes if scene in scene_order)
    if not archived:
        return {}
    positions = {scene: float(index) for index, (_, scene) in enumerate(archived)}
    by_number = sorted((int(scene), positions[scene]) for _, scene in archived if scene.isdigit())
    numbers = [number for number, _ in by_number]
    pending: dict[tuple[float, float], list[str]] = {}
    rest: list[str] = []
    for scene in scenes:
        if scene in positions:
            continue
        if not scene.isdigit() or not by_number:
            rest.append(scene)
            continue
        slot = bisect.bisect_left(numbers, int(scene))
        low = by_number[slot - 1][1] if slot else by_number[0][1] - 1.0
        high = by_number[slot][1] if slot < len(by_number) else by_number[-1][1] + 1.0
        if high <= low:
            # Numeric neighbours can appear in reverse archive order. That
            # gives no usable insertion interval; keep the scene in fallback.
            rest.append(scene)
            continue
        pending.setdefault((low, high), []).append(scene)
    for (low, high), group in pending.items():
        group.sort(key=int)
        step = (high - low) / (len(group) + 1)
        for index, scene in enumerate(group, 1):
            positions[scene] = low + step * index
    next_pos = max(positions.values()) + 1.0
    for scene in sorted(rest, key=natural_scene_key):
        positions[scene] = next_pos
        next_pos += 1.0
    return positions


def _line_sort_key(record: dict, scene_positions: dict[tuple[str, str], float]) -> tuple:
    info = chapter_info(record["chapter"])
    position = scene_positions.get((record["chapter"], record["scene"])) if record["family"] == "GalGame" else None
    scene_key = (0, position) if position is not None else (1,) + natural_scene_key(record["scene"])
    return (
        info.order,
        FAMILY_ORDER.get(record["family"], 50),
        scene_key,
        record.get("_local_order", (record["line_no"], record["sub_no"] or 0)),
        record["line_no"],
        record["sub_no"] or 0,
        record["variant"] or "",
        record["source_key"],
    )


def _scene_metadata(family: str, scene: str, scene_order: dict[str, tuple[int, int]]) -> dict:
    """Expose the evidence behind deterministic listing order, never chronology."""
    archived = scene_order.get(scene) if family == "GalGame" else None
    return {
        "order_source": "archive_table" if archived else "source_key",
        "chronology_status": "unknown",
        "archive_order": archived[0] if archived else None,
        "quest_id": archived[1] if archived and archived[1] else None,
        "quest_source": "validated_archive_id" if archived and archived[1] else None,
    }


def order_lines(records: list[dict], scene_order: dict[str, tuple[int, int]]) -> None:
    galgame_scenes: dict[str, list[str]] = {}
    seen_galgame_scenes: set[tuple[str, str]] = set()
    for record in records:
        if record["family"] == "GalGame":
            identity = record["chapter"], record["scene"]
            if identity not in seen_galgame_scenes:
                seen_galgame_scenes.add(identity)
                galgame_scenes.setdefault(record["chapter"], []).append(record["scene"])
    scene_positions: dict[tuple[str, str], float] = {}
    archived_counts: dict[str, int] = {}
    for chapter, scenes in galgame_scenes.items():
        archived_counts[chapter] = sum(scene in scene_order for scene in scenes)
        for scene, position in _galgame_scene_positions(scenes, scene_order).items():
            scene_positions[(chapter, scene)] = position
    for record in records:
        position = scene_positions.get((record["chapter"], record["scene"]))
        archived_count = archived_counts.get(record["chapter"], 0)
        if (
            record["family"] == "GalGame"
            and record["archive_order"] is None
            and position is not None
            and position < archived_count
        ):
            record["order_source"] = "archive_interpolation"
    annotate_local_order(records)
    records.sort(key=lambda record: _line_sort_key(record, scene_positions))
    for record in records:
        record.pop("_local_order", None)

    acts: dict[str, dict[tuple[str, str], int]] = {}
    for record in records:
        chapter_acts = acts.setdefault(record["chapter"], {})
        key = (record["family"], record["scene"])
        record["scene_act"] = chapter_acts.setdefault(key, len(chapter_acts) + 1)
    _assign_line_ids(records)


def _assign_line_ids(records: list[dict]) -> None:
    """Stable ids keyed by chapter token, not by chapter order.

    The order prefix used to be part of the id, so inserting a chapter (025,
    040, 050 …) renumbered every later line and invalidated downstream
    references.  The token never moves; ordering is carried by ``order``.
    """
    used: set[str] = set()
    by_source: dict[str, str] = {}
    for index, record in enumerate(records, 1):
        chapter = chapter_info(record["chapter"]).short or "X"
        base = f"CH{chapter}_{record['family']}_{record['scene']}_{record['line_no']:04d}"
        if record["sub_no"] is not None:
            base += f"_{record['sub_no']:02d}"
        if record["variant"]:
            base += record["variant"]
        key = record.get("source_key")
        if key in by_source:
            base = by_source[key] + ":F"
        line_id = base
        counter = 2
        while line_id in used:
            line_id = f"{base}_{counter}"
            counter += 1
        used.add(line_id)
        if key:
            by_source.setdefault(key, line_id)
        record["line_id"] = line_id
        record["order"] = index
