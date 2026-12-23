"""Small counterexamples for season-one task, reading and replay boundaries."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from scripts.chapter_reviews import chapter_reviews
from scripts.city_review import action_index, chapter_records
from scripts.reading_plan import Section
from scripts.review_reuse import shared_lines
from scripts.review_view import review_page
from scripts.season_reading import _destination
from zzz_story.playback.city_journey import attach_journey
from zzz_story.playback.city_tasks import trigger_edges
from zzz_story.playback.reading_sources import (
    transition_continuations,
    validate_positions,
)


def task(step, previous, following, offset=0, parent=7):
    return dict(
        step=step,
        chapter="Chapter050",
        title="对照",
        parent=parent,
        parent_name="原始标题",
        city_path=dict(previous=previous, next=following),
        chain=11,
        offset=offset,
        city_targets=[1002],
        city_scripts=[],
        commissions=[],
        completion={},
        activation={},
    )


def test_reviews_respect_splits_merges_and_handoffs_and_do_not_mutate():
    tasks = [
        task(11, [], [9, 8]),
        task(9, [11], [15], 1),
        task(8, [11], [15], 1),
        task(15, [9, 8], [16], 2),
        task(16, [15], [7], 3),
        task(7, [16], [], 4, parent=8),
    ]
    tasks[1]["city_scripts"] = [dict(calls=[dict(node=4, calls=["perform:7"])])]
    before = deepcopy(tasks)
    rows = chapter_records("Chapter050", tasks, [], {}, {})
    assert tasks == before
    assert [s["relations"]["chain"] for s in rows] == [
        [11],
        [9],
        [8],
        [15, 16],
        [15, 16],
        [7],
    ]
    assert [s["step"] for s in rows if s["trigger_verified"]] == [9]
    assert rows[1]["trigger_evidence"] == "direct_city_script_call"
    assert rows[0]["relations"]["branch"] and rows[3]["relations"]["branch"]
    assert rows[3]["parent_name"] == "原始标题"
    assert not rows[0]["direct_calls"]
    assert not review_page("空章", [])
    assert chapter_reviews(
        "other",
        None,
        [],
        [],
        {},
        {},
        {},
        [],
        [],
        [],
        {},
        names={},
        threads={},
        levels=[],
        tips=[],
        narrative={},
    ) == ({}, [])


def test_actions_from_aliases_remain_separate_and_transition_is_not_a_target():
    row = task(11, [], [])
    acts = [
        {"action": "exit", "value": 10502},
        {
            "action": "journey",
            "value": 1050401,
            "target": 1002,
            "start": 1050101,
            "end": 1050401,
        },
    ]
    row["context_evidence"] = [
        dict(media="perform:17", actions=acts, target_values=[1002, 85])
    ]
    scene = dict(
        chapter=row["chapter"],
        media="perform:17",
        context_only=True,
        aliases=["perform:18"],
        sources=[dict(step=11, actions=acts)],
        routes={"F": ["a"], "M": ["b"]},
    )
    events = [
        dict(media="perform:17", side="F", kind="exit", transition=10502),
        dict(media="perform:18", side="M", kind="exit", transition=10504),
    ]
    a, b = chapter_records("Chapter050", [row], [scene], {}, action_index(events))
    assert b["city_targets"] == [1002] and b["target_matches"][0]["other_objects"] == [
        85
    ]
    assert b["effects"]["perform:17"] == {"F": [events[0]]}
    assert b["effects"]["perform:18"] == {"M": [events[1]]}
    assert not b["links"] and not a["trigger_verified"] and not b["trigger_verified"]
    assert b["context_only"] and a["scene_media"] == ["perform:17"]
    assert "]()" not in review_page("章", [a, b])


def test_reuse_compares_line_ids_by_route_without_inventing_an_edge():
    left = {"F": ["a", "b", "c"], "M": ["y", "z"]}
    right = {"F": ["a", "b", "c", "d"], "M": ["x", "y", "z"]}
    match = shared_lines(left, right)
    assert match["F"]["spans"] == [dict(left=0, right=0, count=3, first="a", last="c")]
    assert match["M"]["spans"][0]["right"] == 1
    assert shared_lines(left, {"F": ["y", "z"], "M": ["a"]}) == {}


def _condition(term, quest, state):
    return dict(
        expression=str(term),
        logic="single",
        terms=[
            dict(
                id=term,
                kind=3014,
                quest=quest,
                state=state,
                arguments=f"ID:{quest}|State:{state}",
            )
        ],
    )


def test_progress_jumps_and_tested_missions_are_distinct():
    a = task(11, [], [])
    a["commissions"] = [
        dict(mission=70, condition=90, by_completion=True, battles=[900])
    ]
    point = dict(
        id=12,
        quests=[7],
        activation=_condition(91, 70, 1),
        completion=_condition(92, 11, 3),
        milestone=dict(step=11, mission=70, condition=92),
        next=[],
    )
    clue = dict(id=1, scope="mission", state=3, quest=70, condition=90)
    idx = SimpleNamespace(
        journey={12: point},
        diagnostics={
            "city_objectives": dict(
                checkpoints=[dict(id=6, key="record", steps=[11])], clues=[clue]
            )
        },
    )
    attach_journey(idx, [a], {})
    assert a["checkpoints"] == [dict(id=6, key="record", total=1, position=1)]
    assert a["clue_gates"] == [clue]
    assert "journey_commission" not in a
    edges = [x for x in trigger_edges([a]) if x["relation"].startswith("journey_")]
    assert len(edges) == 2 and all(x["confidence"] == "config" for x in edges)
    assert edges[0]["from"] == dict(kind="mission", id=70)
    assert edges[0]["evidence"]["state"] == 1
    assert edges[1]["to"] == dict(kind="parent", id=7)
    assert (
        edges[1]["evidence"]["quest"] == 11 and edges[1]["evidence"]["condition"] == 92
    )
    point["completion"]["terms"][0]["state"] = 1
    invalid = task(11, [], [])
    invalid["commissions"] = a["commissions"]
    attach_journey(idx, [invalid], {})
    assert "journey_milestones" not in invalid


def test_exit_and_first_spoken_line_need_the_same_asset_node_and_unambiguous_routes():
    tips = [
        dict(
            media="source",
            side=s,
            asset="script",
            at=[1, 2],
            when="exit",
            line="opening",
            source_key="MainChat_Chapter05_0066_01",
            transition=10504,
        )
        for s in "FM"
    ]
    events = [
        dict(
            media="source",
            side=s,
            asset="script",
            at=[1, 2],
            kind="exit",
            transition=10504,
            paths=[[dict(at=[0, 0], branch=0)]],
            conditional=True,
        )
        for s in "FM"
    ]
    base = dict(chapter="Chapter05", family="MainChat", scene="0066")
    narrative = {
        "opening": dict(
            **base, line_no=1, line_type="narration", source_key=tips[0]["source_key"]
        )
    }
    narrative.update(
        {
            s: dict(
                **base, line_id=s, line_no=n, selected_variant=s, line_type="dialogue"
            )
            for s, n in (("F", 3), ("M", 2))
        }
    )
    scenes = {"source": dict(routes={}), "dest": dict(routes={"F": ["F"], "M": ["M"]})}

    def matches():
        return list(
            transition_continuations(tips, scenes, narrative, action_index(events))
        )

    (bridge,) = matches()
    assert (
        bridge["following"] == "dest"
        and bridge["context_only"]
        and not bridge["trigger_verified"]
    )
    assert bridge["routes"]["F"]["first"] == "F"
    for field, value in (
        ("at", [2, 1]),
        ("asset", "alias"),
        ("transition", 10505),
        ("conditional", False),
    ):
        original = events[1][field]
        events[1][field] = value
        assert not matches()
        events[1][field] = original
    narrative["M"]["scene"] = "0004"
    assert not matches()
    narrative["M"]["scene"] = "0066"
    scenes["another"] = deepcopy(scenes["dest"])
    assert not matches()


def test_reading_rejects_misplaced_resume_missing_gap_and_reversed_checkpoints():
    rows = {
        r["step"]: r
        for r in (task(11, [], [12]), task(12, [11], [], 1), task(20, [], [], parent=8))
    }
    rows[11].update(
        resume=dict(scope="parent", target=8, segments=[[20]], condition=5, next=12),
        completion=_condition(5, 8, 3),
    )
    gap = dict(episode=1, position=0)
    entry = dict(**gap, entry={"media": None})
    section = dict(steps=[11, 20, 12], blocks=[dict(scenes=[dict(facts={"gap": gap})])])
    validate_positions([section], [entry], rows, [dict(steps=[11, 12])])
    with pytest.raises(ValueError, match="插入段"):
        validate_positions([dict(section, steps=[11, 12, 20])], [entry], rows, [])
    with pytest.raises(ValueError, match="回放目录"):
        validate_positions([dict(section, blocks=[])], [entry], rows, [])
    with pytest.raises(ValueError, match="独立进度表"):
        validate_positions([section], [entry], rows, [dict(steps=[12, 11])])


def test_later_destination_needs_reciprocal_path_and_exact_dual_route_opening():
    tasks = {
        t["step"]: t for t in (task(11, [], [12]), task(12, [11], [9], 1), task(9, [12], [], 2))
    }
    exit_action = dict(action="exit", value=10504, nodes={"F": [[1,2]], "M": [[1,3]]})
    tasks[9]["context_evidence"] = [dict(media="perform:1", actions=[exit_action])]
    bridge = dict(transition=10504, following="perform:2",
                  routes={"F":{"at":[1,2]}, "M":{"at":[1,3]}})
    section = Section("联络六课", (11,), (1,2))
    scene = dict(media="perform:1", facts=dict(continuation=bridge))
    city = dict(steps=[9])
    _destination(tasks, section, scene, city)
    assert city["destination_path"] == [11,12,9] and city["scope"] == "later_step_destination"
    assert tasks[11]["city_path"]["next"] == [12]
    for bad in ({},dict(continuation=dict(bridge,transition=10505)),
                dict(continuation=dict(bridge,following="perform:3"))):
        with pytest.raises(ValueError, match="双视角"):
            _destination(tasks, section, dict(scene,facts=bad), dict(steps=[9]))
    bridge["routes"]["M"]["at"] = [1,4]
    with pytest.raises(ValueError,match="双视角"):
        _destination(tasks,section,scene,dict(steps=[9]))
    tasks[12]["city_path"]["next"] = [9,10]
    with pytest.raises(ValueError,match="任务链"):
        _destination(tasks,section,scene,dict(steps=[9]))
