"""Read the older Hollow commission, opening and archive battle configurations."""

from __future__ import annotations

import re
import struct
from collections import Counter, defaultdict

from ..story.quests import QuestGraph
from .gameplay import LEGACY_TABLES, DataAssets, SourceMismatch
from .playback_tables import Row, rows


def _table(data: DataAssets, name: str) -> dict[int, Row]:
    if name not in data.tables:
        return {}
    result = {}
    for row in rows(data.tables[name].data):
        key = row.number(0)
        if key in result:
            raise SourceMismatch(f"{name} ID 重复 {key}")
        result[key] = row
    return result


def _configured_battles(data: DataAssets) -> dict[int, dict]:
    levels = _table(data, "LevelData")
    result = {}
    for key, row in _table(data, "BattleEventConfig").items():
        level = row.number(1)
        if (
            key <= 0
            or level <= 0
            or level not in levels
            or not re.fullmatch(r"Level/[\w/-]+\.asset", levels[level].text(2))
        ):
            continue
        result[key] = {
            "id": f"battle:{key}",
            "level": level,
            "asset": levels[level].text(2),
            "before": list(row.numbers(59)),
            "after": list(row.numbers(60)),
        }
    return result


def level_configs(data: DataAssets, legacy: dict) -> dict[int, dict]:
    """Sub-area IDs and their paths are explicit foreign keys. Some paths are shared."""
    configs = {
        b["level"]: {"id": f"level:{b['level']}", "assets": {0: b["asset"]}, "variables": []}
        for key, b in legacy.items()
        if key.startswith("battle:")
    }
    for area, row in _table(data, "SubAreaData").items():
        level = row.number(1)
        if level in configs and area > 0 and re.fullmatch(r"Level/[\w/-]+\.asset", path := row.text(2)):
            configs[level]["assets"][area] = path
            if row.flag(7) and (name := row.text(3)):
                configs[level].setdefault("stage_changes", {})[area] = name
    for key, row in _table(data, "VariableData").items():
        level = row.number(1)
        if level in configs and row.text(3) == "int" and re.fullmatch(r"-?\d+", value := row.text(4)):
            configs[level]["variables"].append({"id": key, "name": row.text(2), "initial": int(value)})
    return configs


def _read(data: DataAssets, graph: QuestGraph, gaps: Counter) -> dict[str, dict]:
    result = {}
    battles = _configured_battles(data)
    used = set()
    missions = _table(data, "HollowQuest")
    groups = defaultdict(list)
    for key, row in _table(data, "BattleGroupConfig").items():
        quest, stage, event = row.number(1), row.number(2), row.number(8)
        if quest not in missions or quest not in graph.nodes:
            gaps["unknown_mission"] += 1
            continue
        if row.text(3) != "Specific" or stage <= 0 or event not in battles:
            gaps["unresolved_battle_group"] += 1
            continue
        groups[quest].append({"id": key, "stage": stage, "event": event})
    # The chessboard list may include several *possible* battles. Its pipe
    # delimiters do not give an execution order. Require a matching Battle
    # event and keep it independent from the regular commission stages.
    hooks = defaultdict(list)
    for key, row in _table(data, "HollowEvent").items():
        if row.text(5) == "Battle" and (match := re.fullmatch(r"BattleID:([1-9]\d*)", row.text(9))):
            hooks[int(match[1])].append(key)
    board = _table(data, "ChessboardLastBattleInfo")
    for quest, mission in missions.items():
        if quest not in graph.nodes:
            continue
        configured = sorted(groups[quest], key=lambda v: v["stage"])
        if [v["stage"] for v in configured] != list(range(1, len(configured) + 1)):
            gaps["non_unique_or_missing_stage"] += 1
            configured = []
        used.update(v["event"] for v in configured)
        related = []
        if quest in board and re.fullmatch(r"[1-9]\d*(?:\|[1-9]\d*)*", value := board[quest].text(1)):
            for event in sorted(set(map(int, value.split("|")))):
                if event in battles and hooks[event]:
                    related.append({"event": event, "hooks": sorted(hooks[event])})
                    used.add(event)
                else:
                    gaps["unconfirmed_board_battle"] += 1
        if not configured and not related:
            continue
        key = f"mission:{quest}"
        result[key] = {"id": key, "client": mission.text(13), "groups": configured, "board": related}
    # A version mapping is a lookup aid. It does not copy stage calls from
    # the referenced commission onto the alternate quest.
    for alias, row in _table(data, "HollowQuestMappingConfig").items():
        target = row.number(1)
        if (
            alias == target
            or f"mission:{target}" not in result
            or f"mission:{alias}" in result
            or alias not in missions
            or alias not in graph.nodes
        ):
            gaps["unresolved_quest_mapping"] += 1
            continue
        left, right = graph.nodes[alias], graph.nodes[target]
        client = missions[alias].text(13)
        if (
            not client
            or client != missions[target].text(13)
            or not left.name_key
            or not left.description_key
            or (left.name_key, left.description_key) != (right.name_key, right.description_key)
        ):
            gaps["conflicting_quest_mapping"] += 1
            continue
        key = f"mapping:{alias}"
        result[key] = {"id": key, "mission": target, "client": client}
    for quest, row in _table(data, "MainCityQuest").items():
        listed = row.numbers(37)
        targets = [m for m in listed if f"mission:{m}" in result]
        if targets and quest in graph.nodes:
            key = f"city:{quest}"
            result[key] = {"id": key, "missions": targets}
            if len(targets) != len(listed):
                result[key]["incomplete"] = True
    for archive, row in _table(data, "ArchiveBattleQuest").items():
        variants = [row.number(s) for s in (11, 12, 13)]
        if archive not in graph.nodes or not all(n in battles for n in variants):
            gaps["unresolved_archive_battle"] += 1
            continue
        key = f"archive:{archive}"
        result[key] = {"id": key, "variants": variants}
        used.update(variants)
    opening = {}
    for key, row in _table(data, "ProcedureConfig").items():
        tag = f"procedure:{key}"
        opening[tag] = {"id": tag, "kind": row.number(1), "value": row.text(2), "next": list(row.numbers(6))}
    if any(
        any(f"procedure:{n}" not in opening for n in item["next"])
        or (item["kind"] == 1 and "archive:" + item["value"] not in result)
        for item in opening.values()
    ):
        gaps["incomplete_opening"] += 1
    else:
        result.update(opening)
    for key in sorted(used):
        result[battles[key]["id"]] = battles[key]
    return result


def load_legacy(data: DataAssets, graph: QuestGraph) -> tuple[dict, dict]:
    missing = sorted(set(LEGACY_TABLES) - data.tables.keys())
    if "BattleEventConfig" in missing or "LevelData" in missing:
        return {}, {"status": "unavailable", "missing": missing}
    gaps = Counter()
    try:
        result = _read(data, graph, gaps)
    except (ValueError, struct.error, IndexError, TypeError, KeyError) as exc:
        return {}, {"status": "unavailable", "reason": type(exc).__name__, "missing": missing}
    return result, {"status": "partial", "missing": missing, "skipped": dict(gaps)}
