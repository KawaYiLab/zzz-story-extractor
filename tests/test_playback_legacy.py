"""The legacy projection must not silently turn an unlock into an observed game event."""

from copy import deepcopy

import flatbuffers
import pytest

from zzz_story.playback.evidence import Evidence
from zzz_story.playback.legacy import (
    groups,
    legacy_tokens,
    linked_battles,
    mission_links,
    opening_episodes,
    procedure,
    step_calls,
)
from zzz_story.playback.legacy_journey import (
    arrange_tracks,
    chapter_milestones,
    milestones,
)
from zzz_story.playback.legacy_order import (
    archive_matches,
    compare_pairs,
    unlock_intervals,
)
from zzz_story.playback.legacy_view import _movie_alias
from zzz_story.playback.plan import Chapter
from zzz_story.playback.preview import View, _city_target_note, playback
from zzz_story.playback.storage import (
    ALL_FILES,
    FILES,
    SCHEMA,
    index_files,
    write_playback,
)
from zzz_story.playback.verification import _check_legacy
from zzz_story.sources.city_npcs import bind_npcs, check_npcs
from zzz_story.sources.gameplay import Asset, DataAssets
from zzz_story.sources.legacy_tables import level_configs, load_legacy
from zzz_story.sources.tables import Quest
from zzz_story.sources.transition_text import bind_transitions
from zzz_story.story.index import QUEST_INDEX
from zzz_story.story.quests import QuestGraph
from zzz_story.textmap import TextMap
from zzz_story.writers import write_json, write_jsonl


def _table(*records):
    b = flatbuffers.Builder(512)
    offsets = []
    for fields in records:
        refs = {}
        for key, value in fields.items():
            if isinstance(value, str):
                refs[key] = b.CreateString(value)
            elif isinstance(value, list):
                b.StartVector(4, len(value), 4)
                for item in reversed(value):
                    b.PrependUint32(item)
                refs[key] = b.EndVector()
        b.StartObject(max(fields) + 1)
        for k, v in fields.items():
            if k in refs:
                b.PrependUOffsetTRelativeSlot(k, refs[k], 0)
            else:
                b.PrependInt32Slot(k, v, 0)
        offsets.append(b.EndObject())
    b.StartVector(4, len(offsets), 4)
    for offset in reversed(offsets):
        b.PrependUOffsetTRelative(offset)
    vec = b.EndVector()
    b.StartObject(1)
    b.PrependUOffsetTRelativeSlot(0, vec, 0)
    b.Finish(b.EndObject())
    return Asset(bytes(b.Output()), "block", "cab")


@pytest.mark.parametrize(
    "issue", [None, "different_name", "ambiguous", "wrong_owner", "override", "missing_table"]
)
def test_city_object_profile_requires_consistent_table_joins(issue):
    avatars = [{0: 23, 2: "Avatar_A"}]
    if issue == "ambiguous":
        avatars.append({0: 24, 2: "Avatar_B"})
    data = DataAssets(
        "test",
        "digest",
        tables={
            "MainCityObject": _table({0: 7, 1: 8, 4: "NPCName_7" if issue == "override" else ""}),
            "NPCSub": _table({0: 8, 1: "NPCName_8"}),
            "AvatarBase": _table(*avatars),
        },
    )
    if issue == "missing_table":
        del data.tables["NPCSub"]
    text = TextMap(
        {
            "NPCName_8": "甲",
            "NPCName_7": "乙",
            "Avatar_A": "乙" if issue == "different_name" else "甲",
            "Avatar_B": "甲",
        },
        "CHS",
    )
    obj = dict(position="Main_Chapter070_Street_NPCPos_7", owners=[5, 6] if issue == "wrong_owner" else [5])
    sources = {k: dict(block="x", cab="y", sha256="a" * 64) for k in data.tables}
    diagnostics = dict(legacy=dict(locations={}), data=dict(tables=sources))
    i = Evidence({}, {}, {}, {}, {}, diagnostics, {"object:7": obj})
    bind_npcs(i, data, text)
    if issue:
        assert not check_npcs(i) and "npc" not in obj
    else:
        assert check_npcs(i) == {7: dict(npc=8, key="NPCName_8", name="甲", avatar=23, avatar_key="Avatar_A")}
        obj["npc"]["key"] = "NPCName_9"
        with pytest.raises(ValueError, match="名称"):
            check_npcs(i)


def test_loading_text_requires_both_typed_links_and_must_not_override_a_literal():
    data = DataAssets(
        "3",
        "sha",
        tables={
            "TransitionConfig": _table({0: 7, 4: 2, 5: 81}, {0: 8, 4: 1, 5: 81}, {0: 9, 4: 2, 5: 82}),
            "LoadingPageTips": _table({0: 81, 3: 4, 5: "key"}, {0: 82, 3: 1, 5: "key"}),
        },
    )
    text = TextMap({"key": "天亮了", "other": "已有说明"}, "CHS")
    cases = [(7, None), (7, ""), (7, "7"), (7, "other"), (7, "key"), (8, None), (9, None), (10, None)]
    proof = {
        "transition_requests": [(s, 0, key, raw) for s, (key, raw) in enumerate(cases)],
        "sections": [[{"say": [raw] if raw else []}] for _, raw in cases],
    }
    scripts = {"chat": deepcopy(proof), "other": deepcopy(proof)}
    report = bind_transitions(scripts, data, text, {"chat"})
    assert report["requests"] == {"exit": 1, "inline": 2, "different_key": 1, "same_key": 1}
    assert all("transition_requests" not in p for p in scripts.values())
    assert "loading" not in scripts["other"]
    assert [v["at"] for v in scripts["chat"]["loading"]] == [[0, 0], [1, 0], [2, 0]]
    assert scripts["chat"]["sections"] == proof["sections"]
    scripts = {"chat": deepcopy(proof)}
    bind_transitions(scripts, data, TextMap({"key": "天亮了", "7": "原文"}, "CHS"), {"chat"})
    assert not any(v["original"] for v in scripts["chat"]["loading"])
    scripts = {"chat": deepcopy(proof)}
    del data.tables["LoadingPageTips"]
    assert bind_transitions(scripts, data, text, {"chat"}) == {"status": "missing_table"}
    assert set(scripts["chat"]) == {"sections"}


@pytest.fixture
def tables():
    data = DataAssets(
        "test",
        "digest",
        tables={
            "LevelData": _table({0: 70, 2: "Level/A.asset"}, {0: 81, 2: "Level/B.asset"}),
            "HollowQuestMappingConfig": _table(),
            "SubAreaData": _table({0: 51, 1: 70, 2: "Level/Other.asset"}, {0: 52, 1: 70, 2: "Level/Other.asset"}),
            "VariableData": _table({0: 71, 1: 70, 2: "Area", 3: "int", 4: "3"}),
            "BattleEventConfig": _table(
                {0: 21, 1: 70, 59: [9, 2, 9], 60: [1]}, {0: 22, 1: 81, 59: [4], 60: [8]}, {0: 23, 1: 81, 59: [6]}
            ),
            "BattleGroupConfig": _table(
                {0: 10, 1: 5, 2: 2, 3: "Specific", 8: 22},
                {0: 11, 1: 5, 2: 1, 3: "Specific", 8: 21},
                {0: 12, 1: 6, 2: 1, 3: "Random", 8: 23},
                {0: 14, 1: 7, 2: 2, 3: "Specific", 8: 23},
            ),
            "HollowQuest": _table({0: 5, 13: "Client_A"}, {0: 6}, {0: 7}),
            "HollowEvent": _table({0: 500, 5: "Battle", 9: "BattleID:23"}, {0: 501, 5: "Other", 9: "BattleID:21"}),
            "ChessboardLastBattleInfo": _table({0: 5, 1: "21|23|23"}),
            "MainCityQuest": _table({0: 30, 37: [5]}),
            "ArchiveBattleQuest": _table({0: 12, 11: 22, 12: 22, 13: 22}),
            "ProcedureConfig": _table({0: 11, 1: 1, 2: "12"}, {0: 19, 1: 2, 2: "3", 6: [11]}),
        },
    )
    return data, QuestGraph({k: Quest(k) for k in (5, 6, 7, 12, 30, 31, 32, 40, 41)})


def _stage(target=None, offset=0):
    terms = [] if not target else [{"id": target + 900, "quest": target, "kind": 3014, "state": 3}]
    return {
        "parent": 1,
        "chain": 30,
        "offset": offset,
        "completion": {"logic": "single" if terms else "unknown", "terms": terms},
    }


def _episode(key, *ids):
    entries = [
        {"archive_id": 1000 + i, "media": f"perform:{n}", "name": f"片段{n}"}
        if n
        else {"archive_id": 12, "battle_name_key": "b", "name": "拦路", "media": None}
        for i, n in enumerate(ids)
    ]
    return {"id": key, "name": f"片段集{key}", "tape": {"id": 1}, "tape_id": 1, "entries": entries}


def test_city_target_note_uses_named_object_without_claiming_a_playback_call():
    index = type("Index", (), {"legacy": {"object:7": {"npc": {"name": "莱卡恩"}}}})()
    step = {"city_targets": [7, 8]}
    assert _city_target_note(index, step) == "任务目标　莱卡恩"
    assert _city_target_note(index, {"city_targets": [8]}) == ""
    assert _city_target_note(index, step, True) == "任务目标　莱卡恩 `7`、主城目标 `8`"


def _index(tables):
    legacy, _ = load_legacy(*tables)
    media = {t: {"id": t, "kind": "Video", "lines": [], "assets": {}} for t in legacy_tokens(legacy)}
    return Evidence({}, {}, media, {40: _episode(40, 4, 0, 8)}, {}, {}, legacy)


def test_specific_groups_preserve_order_and_board_needs_an_exact_battle_event(tables):
    legacy, diag = load_legacy(*tables)
    assert diag["skipped"] == {
        "unresolved_battle_group": 1,
        "unconfirmed_board_battle": 1,
        "non_unique_or_missing_stage": 1,
    }
    assert "mission:6" not in legacy and "mission:7" not in legacy
    assert legacy["city:30"]["missions"] == [5]
    events = list(groups(legacy, 5))
    assert [(e.event, e.stage) for e in events] == [(21, 1), (22, 2)]
    assert events[0].before == ("perform:9", "perform:2", "perform:9")
    assert events[0].after == ("perform:1",)
    assert [(e.event, e.hooks) for e in groups(legacy, 5, board=True)] == [(23, (500,))]
    levels = level_configs(tables[0], legacy)
    assert levels[70]["assets"] == {0: "Level/A.asset", 51: "Level/Other.asset", 52: "Level/Other.asset"}
    assert levels[70]["variables"] == [{"id": 71, "name": "Area", "initial": 3}]
    assert "perform:3" in legacy_tokens(legacy)


def test_optional_legacy_data_failures_never_leave_dangling_opening_references(tables):
    data, g = tables
    del data.tables["ArchiveBattleQuest"]
    legacy, diag = load_legacy(data, g)
    assert diag["skipped"]["incomplete_opening"] and not procedure(legacy)
    assert "mission:5" in legacy
    data.tables["LevelData"] = Asset(b"\xff", "b", "c")
    assert load_legacy(data, g)[1]["status"] == "unavailable"
    del data.tables["LevelData"]
    assert load_legacy(data, g) == ({}, {"status": "unavailable", "missing": ["LevelData"]})


def test_opening_follows_successors_and_rejects_ambiguous_recordings_and_loops(tables):
    i = _index(tables)
    assert [s["id"] for s in procedure(i.legacy)] == ["procedure:19", "procedure:11"]
    assert opening_episodes(i.legacy, i.episodes) == [40]
    i.episodes[41] = _episode(41, 0)
    assert not opening_episodes(i.legacy, i.episodes)
    i.legacy["procedure:11"]["next"] = [19]
    assert not procedure(i.legacy)
    i.legacy["procedure:11"]["next"] = []
    i.legacy["procedure:19"]["next"] = [11, 11]
    assert not procedure(i.legacy)


def test_ambiguous_battle_variants_keep_only_matching_boundary_runs(tables):
    i = _index(tables)
    i.legacy["battle:25"] = {**i.legacy["battle:22"], "id": "battle:25", "before": [8, 4], "after": [8, 1]}
    i.legacy["archive:12"]["variants"] = [22, 25, 22]
    i.episodes[40] = _episode(40, 8, 4, 0, 8, 1)
    hits = archive_matches(i, [40], [])
    assert list(hits) == [(40, 1), (40, 3)]
    i.steps = {32: _stage(40)}
    i.steps[32]["legacy"] = mission_links(i.steps, i.episodes, i.legacy)[32]
    assert tuple(step_calls(i, 32, confirmed_only=True)) == ("perform:4", "perform:8")
    assert (40, 4) not in archive_matches(i, [40], [32])


def test_cross_episode_suffix_requires_complete_match_on_adjacent_tape_rows(tables):
    i = _index(tables)
    i.legacy["battle:22"]["after"] = [8, 9]
    i.episodes = {40: _episode(40, 4, 0), 41: _episode(41, 8, 9)}
    i.steps = {32: _stage(40)}
    i.steps[32]["legacy"] = mission_links(i.steps, i.episodes, i.legacy)[32]
    hits = archive_matches(i, [40, 41], [32])
    assert all(any(x.scope == "condition" for x in hits[41, p]) for p in (0, 1))
    assert compare_pairs(i, [40, 41], hits)[0]["status"] == "agrees"
    i.episodes[41] = _episode(41, 8, 7)
    assert (41, 0) not in archive_matches(i, [40, 41], [32])
    i.episodes[41] = _episode(41, 8, 9)
    i.episodes[41]["tape"] = {"id": 2}
    assert (41, 0) not in archive_matches(i, [40, 41], [32])
    i.episodes = {40: i.episodes[40], 42: _episode(42, 2), 41: _episode(41, 8, 9)}
    assert (41, 0) not in archive_matches(i, [40, 41], [32])


def test_shared_commission_requires_same_chain_same_tape_and_consistent_unlocks(tables):
    i = _index(tables)
    i.legacy["city:31"] = {"id": "city:31", "missions": [5]}
    i.steps = {30: _stage(), 31: _stage(5, 1), 40: _stage(30), 41: _stage(5)}
    i.episodes = {40: _episode(40, 9, 2, 1), 41: _episode(41, 4, 8)}
    links = mission_links(i.steps, i.episodes, i.legacy)
    assert [links[k][0]["matched_group"] for k in (30, 31)] == [11, 10]
    for k in (30, 31):
        i.steps[k]["legacy"] = links[k]
        assert not list(step_calls(i, k, confirmed_only=True))
        assert len(list(linked_battles(i, links[k][0]))) == 1
    hits = archive_matches(i, [40, 41], [30, 31])
    assert hits[41, 0][0].scope == "aligned" and (40, 0) not in hits
    i.steps[31]["chain"] = 31
    assert "matched_group" not in mission_links(i.steps, i.episodes, i.legacy)[30][0]
    i.steps[31]["chain"] = 30
    i.episodes[41]["tape"] = {"id": 2}
    assert "matched_group" not in mission_links(i.steps, i.episodes, i.legacy)[30][0]


def _parallel_commissions(tables):
    i = _index(tables)
    i.legacy["city:30"]["missions"] = [6, 5]
    i.legacy["mission:6"] = {"id": "mission:6", "groups": [dict(id=99, event=23, stage=1)], "board": []}
    i.steps = {30: _stage(), 31: _stage(5), 32: _stage(6)}
    i.steps[30]["subquests"] = [dict(id=31, position=1), dict(id=32, position=2)]
    for key, goal in ((31, 5), (32, 6)):
        child = i.steps[key]
        child["parent"] = None
        child["completion"]["terms"][0]["arguments"] = f"ID:{goal}|State:3"
        child["completion"]["expression"] = str(900 + goal)
    return i


def test_subtasks_match_by_id_with_two_stages_and_verify_old_bundles(tables):
    i = _parallel_commissions(tables)
    old = mission_links(i.steps, {}, i.legacy, subquest_states=False)
    current = mission_links(i.steps, {}, i.legacy)
    assert set(old) == {30} and not any(link["completed_by"] for link in old[30])
    assert current[31] == [dict(mission=5, condition=905, listed=False, listed_by=30)]
    assert current[32] == [dict(mission=6, condition=906, listed=False, listed_by=30)]
    assert [v["completed_by"] for v in current[30]] == [[32], [31]]
    assert not any("condition" in v for v in current[30])
    i.steps[30]["legacy"] = old[30]
    _check_legacy(i, tables[1])
    i.diagnostics["legacy"] = {"subquest_states": 1}
    with pytest.raises(ValueError, match="旧版委托"):
        _check_legacy(i, tables[1])
    for k, links in current.items():
        i.steps[k]["legacy"] = links
    _check_legacy(i, tables[1])
    assert list(step_calls(i, 31, confirmed_only=True))
    assert not list(step_calls(i, 30, confirmed_only=True))
    i.steps[31]["legacy"][0]["listed_by"] = 32
    with pytest.raises(ValueError, match="旧版委托"):
        _check_legacy(i, tables[1])


@pytest.mark.parametrize(
    "bad",
    [
        "unrelated",
        "repeated",
        "state",
        "arguments",
        "target",
        "parent",
        "shared",
        "missing",
        "incomplete",
        "nested",
        "mixed",
        "duplicate_condition",
    ],
)
def test_child_joins_fail_closed_as_a_group(tables, bad):
    i = _parallel_commissions(tables)
    terms = i.steps[32]["completion"]["terms"]
    if bad == "unrelated":
        i.legacy["city:30"]["missions"] = [7, 5]
        i.legacy["mission:7"] = {"id": "mission:7", "groups": [], "board": []}
    elif bad == "repeated":
        i.steps[32]["completion"] = i.steps[31]["completion"]
    elif bad == "state":
        terms[0]["state"] = 2
    elif bad == "arguments":
        terms[0]["arguments"] = "ID:5|State:3"
    elif bad == "target":
        terms[0]["quest"] = 7
    elif bad == "parent":
        i.steps[30]["completion"] = _stage(40)["completion"]
    elif bad == "shared":
        i.steps[34] = {**_stage(), "subquests": [dict(id=32, position=1)]}
    elif bad == "missing":
        del i.steps[32]
    elif bad == "incomplete":
        i.legacy["city:30"]["incomplete"] = True
    elif bad == "nested":
        i.steps[32]["subquests"] = [dict(id=35, position=1)]
    elif bad == "mixed":
        terms.append(dict(terms[0]))
    elif bad == "duplicate_condition":
        terms[0]["id"] = 905
        i.steps[32]["completion"]["expression"] = "905"
    links = mission_links(i.steps, {}, i.legacy)
    assert not ({31, 32} & links.keys())


def _listed_rule(*missions, op="&"):
    terms = [{"id": 800 + n, "kind": 3010, "arguments": f"ID:{n}|State:3"} for n in missions]
    logic = "single" if len(terms) == 1 else "all" if op == "&" else "any"
    return {"logic": logic, "terms": terms, "expression": op.join(str(t["id"]) for t in terms)}


def test_listed_state_is_local_to_the_step_and_old_bundles_still_verify(tables):
    i = _index(tables)
    i.steps = {30: _stage(), 31: _stage(5), 32: _stage()}
    i.steps[30]["completion"] = _listed_rule(5)
    i.steps[31]["completion"]["terms"][0]["state"] = 2
    i.steps[32]["completion"] = _listed_rule(5)
    i.legacy["mission:5"]["groups"].pop()
    i.legacy["city:31"] = dict(id="city:31", missions=[5])
    old = mission_links(i.steps, {}, i.legacy, listed_states=False)
    current = mission_links(i.steps, {}, i.legacy)
    assert current[30] == [dict(mission=5, listed=True, condition=805, condition_kind=3010, state=3)]
    assert current[31] == old[30] == old[31] == [dict(mission=5, listed=True, completed_by=[])]
    assert 32 not in current
    for key, links in old.items():
        i.steps[key]["legacy"] = links
    _check_legacy(i, tables[1])
    i.diagnostics["legacy"] = {"listed_states": 1}
    with pytest.raises(ValueError, match="旧版委托"):
        _check_legacy(i, tables[1])
    i.steps[30]["legacy"] = current[30]
    _check_legacy(i, tables[1])
    i.steps[30]["legacy"][0]["state"] = 2
    with pytest.raises(ValueError, match="旧版委托"):
        _check_legacy(i, tables[1])
    i.diagnostics["legacy"]["listed_states"] = 2
    with pytest.raises(ValueError, match="版本"):
        _check_legacy(i, tables[1])


def test_unresolved_listing_keeps_the_rest_as_context(tables):
    tables[0].tables["MainCityQuest"] = _table({0: 30, 37: [5, 555]})
    i = _index(tables)
    assert i.legacy["city:30"] == dict(id="city:30", missions=[5], incomplete=True)
    step = _stage()
    step["completion"] = _listed_rule(5)
    assert not any("condition" in link for link in mission_links({30: step}, {}, i.legacy)[30])


@pytest.mark.parametrize("op", ["&", "|"])
def test_listed_conditions_require_all_declared_targets_without_ordering_the_battles(tables, op):
    i = _index(tables)
    i.legacy["mission:6"] = {"id": "mission:6", "groups": []}
    i.legacy["city:30"]["missions"] = [6, 5]
    step = _stage()
    step["completion"] = _listed_rule(5, 6, op=op)
    links = mission_links({30: step}, {}, i.legacy)[30]
    assert [(x["mission"], x["condition"]) for x in links] == [(6, 806), (5, 805)]
    step["completion"]["terms"][0]["arguments"] = "ID:5|State:2"
    assert not any("condition" in ref for ref in mission_links({30: step}, {}, i.legacy)[30])


@pytest.mark.parametrize(
    "change", ["wrong", "unlisted", "state", "partial", "type", "duplicate", "logic", "expression"]
)
def test_mismatched_conditions_remain_only_listed(tables, change):
    i = _index(tables)
    step = _stage()
    rule = step["completion"] = _listed_rule(5)
    if change == "wrong":
        rule["terms"][0]["arguments"] = "ID:05|State:3"
    elif change == "unlisted":
        rule["terms"][0]["arguments"] = "ID:6|State:3"
    elif change == "state":
        rule["terms"][0]["arguments"] = "ID:5|State:2"
    elif change == "partial":
        rule["terms"][0]["arguments"] += "|Extra:1"
    elif change == "type":
        rule["terms"][0]["kind"] = 3007
    elif change == "duplicate":
        i.legacy["city:30"]["missions"].append(5)
        step["completion"] = _listed_rule(5, 5)
    elif change == "logic":
        rule["logic"] = "unknown"
    else:
        rule["expression"] = "804"
    assert mission_links({30: step}, {}, i.legacy)[30] == [dict(mission=5, listed=True, completed_by=[])]


def test_review_conflict_and_unconfirmed_hints_stay_out_of_direct_coverage(tables):
    i = _index(tables)
    i.steps = {30: _stage()}
    i.steps[30]["legacy"] = mission_links(i.steps, i.episodes, i.legacy)[30]
    i.episodes = {40: _episode(40, 8, 4)}
    hits = archive_matches(i, [40], [30])
    assert hits[40, 0][0].scope == "listed"
    assert not list(step_calls(i, 30, confirmed_only=True))
    assert compare_pairs(i, [40], hits) == [{"episode": 40, "position": 0, "battles": [22], "status": "conflict"}]
    i.steps[30] = _stage(5)
    i.steps[30]["legacy"] = mission_links(i.steps, i.episodes, i.legacy)[30]
    assert "perform:8" in step_calls(i, 30, confirmed_only=True)
    assert "perform:6" not in step_calls(i, 30, confirmed_only=True)


def test_legacy_view_storage_context_and_no_arbitrary_members(tmp_path, tables):
    i = _index(tables)
    _check_legacy(i, tables[1])
    summary = {
        "schema_version": SCHEMA,
        "method": "static_control_flow",
        "status": "partial",
        "diagnostics": {},
        "files": ALL_FILES,
        "counts": {k: len(getattr(i, k)) for k in ALL_FILES},
    }
    write_playback(tmp_path / "lore", i)
    write_json(tmp_path / "manifest.json", {"playback": summary})
    write_jsonl([{"id": 5, "name": "委托名"}], tmp_path / "lore" / QUEST_INDEX)
    assert "片段集40" in playback(tmp_path, opening=True)
    assert "片段4" in playback(tmp_path, battle=22)
    assert "战后" in playback(tmp_path, media="perform:8")
    assert "走格子" not in playback(tmp_path, quest=5)
    assert "走格子" in playback(tmp_path, quest=5, context=True)
    with pytest.raises(ValueError):
        playback(tmp_path, battle=22, opening=True)
    assert index_files({"files": FILES}) == FILES
    with pytest.raises(ValueError):
        index_files({"files": {**ALL_FILES, "legacy": "other.jsonl"}})
    bad = deepcopy(i)
    bad.legacy["mission:5"]["groups"][0]["stage"] = 6
    with pytest.raises(ValueError):
        _check_legacy(bad, tables[1])


def test_unlocks_are_limited_to_contiguous_entries_and_one_task_track(tables):
    i = _index(tables)
    p = Chapter([[30, 31, 32]], [], [40, 41, 42])
    i.episodes = {k: _episode(k, 8) for k in p.episodes}
    i.steps = {30: _stage(), 31: _stage(), 32: _stage(), 40: _stage(30), 41: _stage(32), 42: _stage(32)}
    assert [it["steps"] for it in unlock_intervals(i, p)] == [[31, 32], []]
    i.steps[41]["completion"]["logic"] = "any"
    assert not unlock_intervals(i, p)
    i.steps[41] = _stage(30)
    p.episodes = [40, 42]
    assert not unlock_intervals(i, p)
    p.episodes = [40, 41, 42]
    p.tracks = [[32, 31, 30]]
    assert all(not interval["steps"] for interval in unlock_intervals(i, p))


def test_alternate_quest_is_lookup_only_and_all_client_keys_must_match(tables):
    data, graph = tables
    data.tables["HollowQuest"] = _table({0: 5, 13: "client"}, {0: 6, 13: "client"}, {0: 7, 13: "other"})
    data.tables["HollowQuestMappingConfig"] = _table({0: 6, 1: 5}, {0: 7, 1: 5})
    updated = QuestGraph({**graph.nodes, **{n: Quest(n, "name", "desc") for n in (5, 6, 7)}})
    legacy, diag = load_legacy(data, updated)
    assert legacy["mapping:6"]["mission"] == 5 and "mission:6" not in legacy
    assert "mapping:7" not in legacy and diag["skipped"]["conflicting_quest_mapping"] == 1
    assert not mission_links({31: _stage(6)}, {}, legacy)
    assert "condition" not in mission_links({30: _stage(6)}, {}, legacy)[30][0]
    assert "mapping:6" not in load_legacy(data, graph)[0]


def test_journey_requires_both_quest_keys_gate_jump_and_resource_group(tables):
    i = _index(tables)
    graph = QuestGraph({5: Quest(5, name_key="quest", description_key="intro")})
    i.steps = {30: {**_stage(5), "resource_groups": [90], "legacy": [{"mission": 5, "condition": 905}]}}
    i.episodes[40]["tape"]["resource_groups"] = [90]
    i.journey = {
        6: {"id": 6, "kind": 1, "chapter": 4, "next": [3]},
        3: {
            "id": 3,
            "kind": 2,
            "next": [],
            "chapter": 4,
            "name_key": "quest",
            "description_key": "intro",
            "completion": _stage(30)["completion"],
            "quests": [30],
        },
    }
    point = milestones(i, graph)[3]
    assert point == {"step": 30, "mission": 5, "condition": 930}
    i.journey[3]["milestone"] = point
    assert chapter_milestones(i, [40], [30]) == [{"node": 3, **point}]
    assert not chapter_milestones(i, [40], [])
    for field, bad in (
        ("name_key", "q"),
        ("description_key", "wrong"),
        ("quests", [22]),
        ("completion", _stage(22)["completion"]),
    ):
        clone = deepcopy(i)
        clone.journey[3][field] = bad
        assert not milestones(clone, graph)
    i.journey[3]["next"] = [6]
    assert not chapter_milestones(i, [40], [30])
    i.journey[3]["next"] = []
    i.episodes[40]["tape"]["resource_groups"] = [91]
    assert not chapter_milestones(i, [40], [30])


def test_journey_reorders_whole_chains_only_when_all_markers_are_consistent():
    tracks = [[1, 2], [3, 4]]
    assert arrange_tracks(tracks, [{"step": 3}, {"step": 2}]) == [[3, 4], [1, 2]]
    for keys in ([3], [3, 2, 4], [4, 3, 1]):
        assert arrange_tracks(tracks, [{"step": k} for k in keys]) == tracks


def test_board_requires_ordered_unique_sequence_and_remains_independent(tables):
    i = _index(tables)
    i.legacy["battle:23"]["before"] = [6, 7]
    i.steps = {30: {**_stage(5), "legacy": [{"mission": 5, "condition": 905}]}}
    i.episodes = {40: _episode(40, 6, 7)}
    hits = archive_matches(i, [40], [30])
    assert hits[40, 1][0].scope == "board" and (40, 0) in hits
    assert "perform:6" not in step_calls(i, 30, confirmed_only=True)
    for ids in ([6, 7, 6], [6, 0, 7], [7, 6]):
        i.episodes = {40: _episode(40, *ids)}
        assert not archive_matches(i, [40], [30])


def test_movie_alias_requires_same_resources_and_subtitle_tracks(tables):
    i = _index(tables)
    v = View(i, {}, "F", False, False, {})
    for n, m, f in ((1, "x", "y"), (2, "y", "x")):
        i.media[str(n)] = {
            "movie": {"tracks": {"left": {}, "right": {}}},
            "lines": ["s", "t"],
            "assets": {"M": m, "F": f},
            "movie_lines": {"M": [m], "F": [f]},
        }
    assert _movie_alias(v, "1", {"2"}) == "2"
    i.media["2"]["movie_lines"]["M"] = ["x"]
    assert not _movie_alias(v, "1", {"2"})


def test_replay_description_is_not_presented_as_a_line(tables):
    i = _index(tables)
    i.episodes[40] = _episode(40, 4, 8)
    for item in i.episodes[40]["entries"]:
        item.update(description_key="desc", description="相同的简介")
    v = View(i, {}, "F", False, False, {})
    body = "\n".join(v.episode(40))
    assert body.count("回放简介") == 1 and body.count("相同的简介") == 1
    assert "暂无可核验的中文字幕" in body
