"""Regression tests for historical commission and board entries."""

from types import SimpleNamespace

import pytest

from scripts.branch_assessment import assessment_links
from scripts.branch_history import load_history
from scripts.branch_level_checks import (
    _board_links,
    _hooks,
    _matches_area,
    _matches_battle,
)
from scripts.branch_level_history import _board_numbers, _events, _mission
from scripts.build_branch_history import records


def test_floor_identity_is_not_map_id_alone():
    floors = {"rows": [{"map": 8, "floor": 1, "events": [12]}, {"map": 8, "floor": 2, "events": [13]}]}
    assert records(floors, [2], primary=(0, 1)) == {(8, 1): [[12]], (8, 2): [[13]]}
    for value in (1, True):
        floors["rows"][1]["floor"] = value
        with pytest.raises(ValueError):
            records(floors, [2], primary=(0, 1))


def test_battle_list_is_not_an_execution_chain_or_an_untyped_reference():
    assert _board_numbers("41|19") == [41, 19]
    for raw in ("41|41", "41&19", "41|", "0", "41,19"):
        with pytest.raises(ValueError):
            _board_numbers(raw)
    refs = {1: ["Event", "BattleID:41"], 2: ["Battle", "BattleID:41"], 3: ["Event", "BattleID:19"]}
    rows = {41: [1, [8], [4]], 19: [1, [], []]}
    typed = _events(set(rows), refs, rows, True)
    assert _board_links({"board": [41, 19]}, typed) == [{"event": 41, "hooks": [2]}]
    untyped = _events(set(rows), {k: [r[1]] for k, r in refs.items()}, rows, False)
    assert untyped[41]["mentions"] == [[1, None], [2, None]]
    assert not _hooks(untyped[41])


def test_quest_group_is_a_foreign_key_and_has_no_implicit_entry():
    quest = {10: ["Title", 3, "", "", [], [], "", ""]}
    group = {1: [20, 1, "Specific", 8]}
    hollow = {10: [0, "HollowClient_10", 20]}

    def read():
        return _mission(10, quest, {}, hollow, group, {}, {}, {}, {})

    assert read()["stages"] == [{"id": 1, "stage": 1, "event": 8}]
    group[1][1] = 2
    with pytest.raises(ValueError, match="阶段"):
        read()
    group[1][1] = 1
    group[2] = [10, 1, "Specific", 10]
    with pytest.raises(ValueError, match="另一套"):
        read()


def test_same_level_does_not_authorize_another_events_dialogue_or_variable():
    data = {"battle:7": dict(level=22, before=[], after=[84], asset="a"),
            "battle:8": dict(level=22, before=[], after=[], asset="a"),
            "level:22": dict(variables=[{"initial": 1}], scripts=[dict(area=0, asset="a")])}
    index = SimpleNamespace(legacy=data)
    cfg = dict(level=22, before=[], after=[84])
    paths = dict(assets={"0": "a"}, variables=[{"initial": 1}], changes={})
    assert _matches_battle(index, 7, cfg, paths)
    assert not _matches_battle(index, 8, cfg, paths)
    assert not _matches_battle(index, 7, cfg, None)
    assert _matches_area(index, 22, paths)
    paths["variables"][0]["initial"] = 2
    assert not _matches_area(index, 22, paths)


def test_old_battle_and_replay_links_stop_when_their_own_gate_disappears():
    refs, history, _, _ = load_history()
    checks = history["state_checks"]
    for name in ("level_events", "level_missions", "level_assets"):
        assert [v for g in checks[name] for v in g["versions"]] == list(refs)
    early, revised, *rest = checks["level_events"]
    assert early["versions"] == ["1.1", "1.2", "1.3"]
    assert not revised["data"]["30111255"]["before"]
    assert _hooks(early["data"]["30111255"]) == [199003009]
    assert not _hooks(rest[-1]["data"]["30111255"])
    refs = list(assessment_links(10021112, checks))
    assert [x[0] for x in refs] == ["perform:5019006", "perform:10090005"]
    assert [x[2]["ordinal"] for x in refs] == [0, 1]
    assert len(list(assessment_links(10021109, checks))) == 2
    assert len(list(assessment_links(10021113, checks))) == 6
    early["data"]["30111255"]["before"].reverse()
    with pytest.raises(ValueError, match="战斗前后"):
        list(assessment_links(10021112, checks))
    checks["replays"][0]["data"]["12215102"]["checks"][0][1] = 10021202
    with pytest.raises(ValueError, match="早期回放"):
        list(assessment_links(10021113, checks))
