"""Small adversarial examples, independent of the game snapshot."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from flatbuffers import flexbuffers

from zzz_story.playback.city_route import (
    decisions,
    placement,
    sibling_targets,
    state,
    track,
)
from zzz_story.playback.city_tasks import trigger_edges
from zzz_story.playback.epilogue_route import (
    connect_epilogue,
    reviewed_digest,
    verify_epilogue,
)
from zzz_story.playback.epilogue_sequence import connect_sequence, verify_sequence
from zzz_story.playback.preview import playback
from zzz_story.sources import city_objectives as objectives
from zzz_story.sources.gameplay import Asset, DataAssets
from zzz_story.textmap import TextMap


class Row:
    def __init__(self, slots):
        self.slots = slots

    def number(self, k):
        return self.slots.get(k, 0)

    def text(self, k):
        return self.slots.get(k, "")

    def numbers(self, k):
        return self.slots.get(k, ())


def _input(monkeypatch):
    position = "Main_Chapter040_Street_NPCPos_55"
    raw = flexbuffers.Dumps(
        {
            position: dict(
                ID=position,
                AreaID=99,
                Selection=7,
                PositionX=3.5,
                PositionY=0,
                PositionZ=-3,
            )
        }
    )
    tables = {
        "MainCityQuest": {800: Row({2: 1, 10: 7, 11: 99, 36: (7,), 38: (55,)})},
        "QuestConfig": {800: Row({3: "desc", 4: "target"})},
        "MainCityObject": {55: Row({1: 2, 2: position, 41: (501,)})},
        "NPCSub": {2: Row({1: "NPCName_2"})},
        "AvatarBase": {123: Row({2: "Avatar_W"})},
        "InteractData": {55: Row({2: "false"}), 501: Row({2: "call"})},
        "PhotoQuest": {9: Row({1: 1, 3: 1})},
        "PhotoData": {4: Row({2: 1, 3: 55, 4: "Photo_Head", 13: (9,)})},
        "MainCityGraphConfig": {502: Row({1: "else", 3: (800, 900), 6: "script"})},
        "PsTask": {
            12: Row({2: "name", 3: 1, 5: (800,)}),
            13: Row({3: 1, 5: (800, 900)}),
        },
    }
    data = DataAssets("rev", "")
    data.tables = {k: Asset(b"", "block", "cab") for k in tables}
    data.tables["NPCTransformSplit"] = Asset(raw, "block", "cab")
    text = TextMap(
        {
            "NPCName_2": "哲",
            "Avatar_W": "哲",
            "false": "碰巧同号",
            "call": "休息",
            "target": "去看看",
            "desc": "找哲",
        },
        "CHS",
    )
    index = SimpleNamespace(
        steps={
            800: dict(id=800, parent=99, city_targets=[55]),
            900: dict(parent=100, city_targets=[55]),
        },
        media={},
        diagnostics={
            "season_one": dict(status="checked", entries=[99]),
            "data": {"tables": {name: asset.reference() for name, asset in data.tables.items()}},
        },
    )
    monkeypatch.setattr(objectives, "_table", lambda a, k: tables.get(k, {}) if k in a.tables else {})
    return index, data, text, tables


def test_city_object_references_are_typed_and_versioned(monkeypatch):
    index, data, text, tables = _input(monkeypatch)
    objectives.connect_objectives(index, data, text)
    objectives.check_objectives(index)
    report = index.diagnostics["city_objectives"]
    assert report["steps"] == 1 and "city_objective" not in index.steps[900]
    assert report["checkpoints"] == [dict(id=12, key="name", steps=[800])]
    assert report["graphs"] == [dict(id=502, task=800, script="script", override="")]
    task = index.steps[800]["city_objective"]
    assert task["target"] == "去看看" and task["description"] == "找哲"
    (obj,) = task["objects"]
    assert obj["name"] == "哲" and obj["avatar"] == 123
    assert obj["location"] == dict(area=99, section=7, xyz=[3.5, 0, -3])
    assert obj["interactions"] == [dict(id=501, key="call", name="休息")]
    assert obj["subjects"] == [dict(record=4, group=9, point="Photo_Head")]
    obj["tag"] = 999
    with pytest.raises(ValueError, match="主城目标"):
        objectives.check_objectives(index)


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "unchecked",
        "missing_optional",
        "ambiguous",
        "conflict",
        "partial",
        "broken",
    ],
)
def test_objective_enrichment_never_invents_a_trigger(monkeypatch, case):
    index, data, text, tables = _input(monkeypatch)
    if case == "missing":
        data.tables.pop("MainCityQuest")
    elif case == "unchecked":
        index.diagnostics["season_one"]["status"] = "partial"
    elif case == "missing_optional":
        for name in list(objectives._OPTIONAL):
            data.tables.pop(name, None)
            index.diagnostics["data"]["tables"].pop(name, None)
    elif case == "ambiguous":
        tables["AvatarBase"][124] = Row({2: "Avatar_W"})
        tables["PhotoData"][4].slots[13] = (9, 10)
        tables["MainCityObject"][55].slots.pop(41)
    elif case == "conflict":
        tables["MainCityQuest"][800].slots[11] = 101
    elif case == "partial":
        tables["MainCityQuest"].clear()
    else:
        data.tables["NPCTransformSplit"] = Asset(b"", "block", "cab")
    objectives.connect_objectives(index, data, text)
    if case in ("missing", "unchecked"):
        assert "city_objectives" not in index.diagnostics
    elif case in ("conflict", "broken", "partial"):
        assert "city_objective" not in index.steps[800]
        assert index.diagnostics["city_objectives"]["status"] == "unavailable"
    else:
        (obj,) = index.steps[800]["city_objective"]["objects"]
        assert not ({"interactions", "subjects", "avatar"} & obj.keys())
    objectives.check_objectives(index)
    assert "city_reading" not in index.steps[800]
    connect_epilogue(index, {})
    connect_sequence(index, {})
    verify_epilogue(index, {})
    assert not verify_sequence(index, {})


@pytest.mark.parametrize(
    "field,value",
    [
        ("ID", "other"),
        ("PositionX", float("nan")),
        ("Selection", 0),
        ("AreaID", False),
        ("PositionZ", "0"),
    ],
)
def test_location_requires_matching_id_finite_coordinates_and_area(field, value):
    location = dict(ID="pt", AreaID=4, Selection=9, PositionX=1, PositionY=2, PositionZ=3)
    location[field] = value
    assert objectives._location({"pt": SimpleNamespace(Value=location)}, "pt") is None


def test_distance_can_only_distinguish_comparable_unambiguous_targets():
    prefix = "Main_Chapter001_Street"
    player = prefix + "_PlayerPos_During"

    def actor(tag, x, area=10):
        return dict(
            tag=tag,
            position=f"{prefix}_NPCPos_{tag}",
            npc=7,
            location=dict(section=2, area=area, xyz=[x, 0, 0]),
        )

    focus = actor(11, 1)
    other = actor(12, 5)
    unrelated = actor(13, 0, area=11)
    script = dict(sections=[[{"say": []}]], city_marks=[[0, 0, "position", player]])
    index = SimpleNamespace(
        media={"t": dict(dialogue={"asset": script}, assets={"M": "asset", "F": "asset"})},
        steps={1: dict(id=1, city_objective=dict(objects=[focus, other, unrelated]))},
        diagnostics={"city_objectives": {"points": {player: dict(section=2, area=10, xyz=[0, 0, 0])}}},
    )
    assert placement(index, 1, focus, "t")["comparisons"] == [
        dict(tag=11, distance=1),
        dict(tag=12, distance=5),
    ]
    other["location"]["xyz"][0] = -1
    with pytest.raises(ValueError, match="落点区分"):
        placement(index, 1, focus, "t")
    other["location"]["xyz"][0] = 3
    script.update(
        sections=[
            [{"options": [["yes", [1, 0]], ["no", [2, 0]]]}],
            [{"say": []}],
            [{"say": []}],
        ],
        city_marks=[[1, 0, "position", player]],
    )
    with pytest.raises(ValueError, match="所有路径"):
        placement(index, 1, focus, "t")


def test_tracks_require_reciprocal_edges_same_group_and_single_completion_state():
    a = dict(parent=1, chain=9, offset=0, city_path=dict(previous=[], next=[3]))
    b = dict(parent=1, chain=9, offset=1, city_path=dict(previous=[9], next=[]))
    index = SimpleNamespace(steps={9: a, 3: b})
    assert track(index, 9, 3) == [9, 3]
    for alternate in [
        dict(chain=2),
        dict(resource_groups=[1]),
        dict(parent=2),
        dict(offset=2),
        dict(city_path=dict(previous=[], next=[])),
    ]:
        index.steps[3] = {**b, **alternate}
        with pytest.raises(ValueError):
            track(index, 9, 3)
    term = dict(kind=3014, id=4, quest=42, state=3, arguments="ID:42|State:3")
    step = dict(completion=dict(logic="single", expression="4", terms=[term]))
    assert state(step, "completion", 42) == dict(condition=4, quest=42, state=3)
    term["arguments"] = "ID:42|State:2"
    with pytest.raises(ValueError, match="状态条件"):
        state(step, "completion", 42)


def test_siblings_are_identified_by_both_profiles_not_list_order():
    profiles = {
        "F": dict(id=1, key="Avatar_W", name="哲"),
        "M": dict(id=2, key="Avatar_B", name="铃"),
    }
    index = SimpleNamespace(diagnostics={"legacy": {"locations": {"siblings": profiles}}})
    wise = dict(avatar=1, avatar_key="Avatar_W", name="哲", tag=41)
    belle = dict(avatar=2, avatar_key="Avatar_B", name="铃", tag=42)
    assert sibling_targets(index, [belle, wise]) == {"F": wise, "M": belle}
    assert not sibling_targets(index, [wise, dict(belle, name="哲")])
    assert not sibling_targets(index, [wise, dict(belle, tag=41)])


def _confirmation():
    first = dict(at=[0, 1], branch=0)
    ask = dict(at=[1, 0], branch=0)
    event = dict(kind="write", name="EnterMainQuest", conditional=True)
    return dict(
        routes={
            s: dict(
                events=[
                    dict(event, at=[2, 0], when="确认", value=1, paths=[[first, ask]]),
                    dict(
                        kind="exit",
                        at=[2, 1],
                        when="确认",
                        transition=77,
                        conditional=True,
                        paths=[[first, ask]],
                    ),
                    dict(
                        event,
                        at=[3, 0],
                        when="等待",
                        value=0,
                        paths=[[first, dict(ask, branch=1)], [dict(first, branch=1)]],
                    ),
                ]
            )
            for s in "FM"
        }
    )


@pytest.mark.parametrize(
    "pos,changes",
    [
        (0, dict(value=True)),
        (1, dict(at=[4, 1])),
        (1, dict(transition=44)),
        (2, dict(value=1)),
        (2, dict(paths=[[dict(at=[0, 1], branch=1)]])),
    ],
)
def test_confirmation_must_preserve_cancellation_on_both_routes(pos, changes):
    cue = _confirmation()
    decisions(cue, "EnterMainQuest", confirm=True, transition=77)
    cue["routes"]["F"]["events"][pos].update(changes)
    with pytest.raises(ValueError):
        decisions(cue, "EnterMainQuest", confirm=True, transition=77)


def test_review_edges_are_not_calls_or_canonical_order():
    cue = dict(_confirmation(), role="related", media="perform:333")
    task = dict(
        step=17,
        chapter="Chapter070",
        city_targets=[23],
        city_objective=dict(objects=[dict(tag=23, interactions=[dict(id=23, key="test", name="test")])]),
        city_reading=dict(context_only=True, scenes=[cue]),
    )
    result = trigger_edges([task])
    assert {r["relation"] for r in result} == {
        "task_target",
        "object_interaction",
        "review_scene",
        "chat_write",
    }
    assert next(r for r in result if r["relation"] == "review_scene")["confidence"] == "context"
    assert len([r for r in result if r["relation"] == "chat_write"]) == 4
    edge = next(r for r in result if r["relation"] == "object_interaction")
    assert edge["to"] != edge["from"] and edge["to"]["id"] == edge["from"]["id"]


def test_reviewed_text_checks_interior_dialogue_even_if_ids_and_count_survive():
    index = SimpleNamespace(media={"t": dict(kind="Ongoing", lines=["a", "b", "c"])})
    rows = {
        k: dict(
            line_id=k,
            chapter="Chapter070",
            scene="1",
            family="Ongoing",
            source_key=k,
            text=k,
        )
        for k in "abc"
    }
    candidate = deepcopy(rows)
    candidate["b"]["text"] = "另一处对话"
    assert reviewed_digest(index, rows, ["t"]) != reviewed_digest(index, candidate, ["t"])


@pytest.mark.parametrize(
    "args",
    [
        {"chapter": "Chapter070"},
        {"chapter": "Chapter020", "route": "M"},
        {"chapter": "Chapter070", "route": "F", "scene": "7"},
        {"chapter": "Chapter070", "route": "M", "gaps": True},
    ],
)
def test_sequence_option_does_not_replace_normal_replay_or_default_route(tmp_path, args):
    with pytest.raises(ValueError, match="--sequence"):
        playback(tmp_path, sequence=True, **args)
