"""A replay condition proves availability, even if the live level script is absent."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.playback.branch_archive import alternate_gates, branch_tapes
from zzz_story.playback.relations import condition
from zzz_story.sources.playback_tables import Condition, GameplayTables


def _index():
    tables = GameplayTables(conditions={
        k: Condition(3014, f"ID:{q}|State:3") for k, q in enumerate([90, 80, 13, 10, 11], 1)
    })
    steps = {}
    for parent, path in [(20, [90, 92, 10]), (21, [80, 72, 11])]:
        for i, k in enumerate(path):
            steps[k] = dict(
                parent=parent, chain=path[0], offset=i, resource_groups=[parent],
                city_path=dict(previous=path[i-1:i] if i else [], next=path[i+1:i+2]),
                completion=condition("3" if i == 1 else "", tables),
            )
    steps[13] = dict(activation=condition("1|2", tables))
    episodes = {}
    for eid in (403, 401):
        steps[eid] = dict(activation=condition("4|5", tables), completion=condition("4|5", tables))
        entries = [dict(archive_id=eid * 100 + n, media=None) for n in (2, 5)]
        episodes[eid] = dict(id=eid, name=str(eid), tape_id=30, tape=dict(id=30, name="调查"), entries=entries)
    return SimpleNamespace(steps=steps, episodes=episodes)


def _tapes(index, **kwargs):
    checks = {10: {"parallel_tasks": [dict(peer=11, same_targets=True, same_completion=True)]}}
    return list(branch_tapes(index, checks, {10}, {}, **kwargs))


def test_alternative_tape_preserves_table_order_and_empty_entries():
    index = _index()
    [(key, tape)] = _tapes(index)
    assert key == 10 and tape["alternatives"] == [10, 11]
    assert tape["scope"] == "replay_only" and tape["trigger_verified"] is False
    assert [e["episode"] for e in tape["episodes"]] == [403, 401]
    assert [p["entry"]["archive_id"] for e in tape["episodes"] for p in e["entries"]] == [
        40302, 40305, 40102, 40105,
    ]
    assert not any("scene" in p for e in tape["episodes"] for p in e["entries"])
    assert not _tapes(index, excluded={401})
    assert not list(branch_tapes(index, {}, {10}, {}))


@pytest.mark.parametrize("case", ["other_gate", "missing_step", "separate", "split", "duplicate", "different_quest"])
def test_unverified_bridges_and_partial_tapes_stay_unassigned(case):
    index = _index()
    if case == "other_gate":
        index.steps[401]["activation"]["terms"][1]["state"] = 1
    if case == "missing_step":
        index.steps.pop(403)
    if case == "separate":
        index.steps[11]["chain"] = 11
    if case == "split":
        index.steps[72]["city_path"]["next"].append(15)
    if case == "duplicate":
        rule = index.steps[403]["activation"]
        rule["expression"] = "4|4"
        rule["terms"][1] = deepcopy(rule["terms"][0])
        index.steps[403]["completion"] = deepcopy(rule)
        assert not alternate_gates(index.steps[403])
    if case == "different_quest":
        index.steps[72]["completion"]["terms"][0].update(quest=14, arguments="ID:14|State:3")
    assert not _tapes(index)
