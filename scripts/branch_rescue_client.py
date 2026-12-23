"""Verify rescue objectives and explicit interaction references in the client's own tables."""

from __future__ import annotations

import json
from math import dist

from flatbuffers import flexbuffers

from scripts.branch_rescue_history import (
    MENU_FILE,
    NEW_TRANSITIONS,
    OLD,
    PARENT,
    SPAWN,
    TAPE,
    TWINS,
    check_text,
    menu_entry,
    project_city,
    registrations,
)
from scripts.branch_rescue_messages import current_letters
from zzz_story.fetch import sha256_file
from zzz_story.playback.city_route import require
from zzz_story.sources.city_objectives import _location
from zzz_story.sources.legacy_tables import _table

TABLES = ("QuestConfig", "MainCityQuest", "MainCityObject", "MainCityObjectState", "InteractData",
          "MainCityGraphConfig", "NPCTransformSplit", "SpecialQuest", "HollowArchive", "MessageGroupConfig",
          "MessageNPC", "MessageConfig", "ConditionConfig")


def _check_menu(manifest, bindings, cache, config_cache):
    from scripts.build_branch_history import records

    checksum = manifest["files"][MENU_FILE]["sha256"]
    candidates = [root / MENU_FILE for root in (cache, config_cache) if root]
    path = next((p for p in candidates if p.is_file() and sha256_file(p) == checksum), None)
    require(path, "缺少同版本秘闻菜单，请用 --config-cache 指向含 FileCfg 的目录")
    entries = records(json.loads(path.read_bytes()), [0, 2, 3, 4, 5, 13], primary=1)
    menu_entry(entries, later=True)
    bindings["files"][MENU_FILE] = checksum


def _spawns(data, city):
    transforms = flexbuffers.GetRoot(data.tables["NPCTransformSplit"].data).AsMap
    actors = {k: row for group in city.values() for k, row in group["objects"].items()}
    positions = {k: _location(transforms, row[1]) for k, row in actors.items()}
    require([k for k, p in positions.items() if not p] == ["616701008"], "搜救角色站位字段缺失或出现新位置")
    points = city["alternate"]["transitions"]
    locations = {k: _location(transforms, row[3]) for k, row in points.items()}
    require([(locations[str(k)]["area"], locations[str(k)]["section"]) for k in NEW_TRANSITIONS] ==
            [(2001, 2), (1001, 1), (2001, 2), (2001, 2)] and
            all(row[:3] == [0, 0, False] for row in points.values()), "秘闻定位点已启用或所在区域变化")
    old, new = positions["2019"], positions["616701009"]
    require(actors["2019"][::2] == actors["616701009"][::2] == [100172061, 200301]
            and old["area"] == new["area"] == 1001 and old["section"] == new["section"] == 1
            and city["original"]["defaults"]["2019"] == [10000013]
            and not city["alternate"]["defaults"]["616701009"], "拉面店任务对象或默认交互变化")
    require(positions["2186"] == positions["2199"] and actors["2186"][0] != actors["2199"][0],
            "两名治安官的站位或身份变化")
    return dict(actors=positions, transitions=locations, ramen_distance=round(dist(old["xyz"], new["xyz"]), 6))


def current_rescue(manifest, bindings, cache, config_cache, data, text, perform, archive):
    _check_menu(manifest, bindings, cache, config_cache)
    quests = {
        k: [r.text(1), r.number(2), r.text(3), r.text(4), sorted(r.numbers(23)), sorted(r.numbers(30)),
            r.text(11), r.text(12)]
        for k, r in _table(data, "QuestConfig").items()
        if k in (*OLD, *TWINS, PARENT, 10030250, 10021174, 10021185)
    }
    rules = {k: [r.number(4), r.text(1), r.number(5), r.number(6)] for k, r in _table(data, "ConditionConfig").items()}
    city = project_city(
        quests,
        {k: [r.number(2), r.text(6), r.number(10), r.number(11), list(r.numbers(37)), list(r.numbers(38))]
         for k, r in _table(data, "MainCityQuest").items()},
        {k: [r.number(1), r.text(2), r.number(24), list(r.numbers(41))]
         for k, r in _table(data, "MainCityObject").items()},
        {k: [r.text(i) for i in range(3, 12)] for k, r in _table(data, "MainCityObjectState").items()},
        {k: [r.text(2)] for k, r in _table(data, "InteractData").items()},
        {k: [r.number(4), r.number(5), r.flag(6), r.text(7)] for k, r in _table(data, "TransitionConfig").items()},
        rules, {k: [r.numbers(3)] for k, r in _table(data, "MainCityGraphConfig").items()},
        later=True, options=True,
    )
    specials = _table(data, "SpecialQuest")
    parent = specials[PARENT]
    tape = _table(data, "HollowArchive")[10018]
    require(10030250 not in specials and parent.text(17) == SPAWN and parent.number(19) == PARENT
            and parent.numbers(38) == (10107,) and [tape.text(1), tape.text(11)] == TAPE
            and tape.numbers(16) == (10217,), "秘闻起始站位、父任务或录像带资源变化")
    return dict(city=city, positions=_spawns(data, city), registrations=registrations(perform, archive),
                letters=current_letters(data, text, rules), text=check_text(text, later=True),
                task_resources=list(parent.numbers(38)), tape_resources=list(tape.numbers(16)), start=parent.text(17))
