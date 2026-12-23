"""The outgoing confirmation and the choice at the meeting are separate."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.playback.city_travel import _confirmation, travel_links
from zzz_story.sources.city_travel import travel_sources

_ZONE = "Main_Chapter070_Port"
_BASE = "Main_Chapter070_Workshop"
_FAMILY = {"M": dict(id=2, key="Avatar_B", name="铃"), "F": dict(id=1, key="Avatar_W", name="哲")}


def _origin():
    return dict(
        city_marks=[[3, 1, "exit", 80]],
        sections=[
            [{"gender": {"M": [1, 0], "F": [5, 0]}}],
            [{"say": []}, {"say": ["m"]}, {"options": [["yes", [2, 0]], ["later", [4, 0]]]}],
            [{"confirm": [[3, 0], [4, 0]]}],
            [{"set": {"EnterMainQuest": 1}}, {"say": []}],
            [{"set": {"EnterMainQuest": 0}}],
            [{"say": []}, {"say": ["f"]}, {"jump": [1, 2]}],
        ],
    )


def _meet():
    return dict(
        city_marks=[
            [0, 0, "position", _ZONE + "_PlayerPos_B777_InDialog_1"],
            [0, 0, "show", 32],
            [0, 0, "show", 31],
        ],
        sections=[
            [{"say": []}, {"say": ["meet"]}, {"options": [["wait", [2, 0]], ["go", [1, 0]]]}],
            [{"set": {"EnterHollowQuest": 1}}, {"say": []}],
            [{"set": {"EnterHollowQuest": 0}}, {"jump": [1, 1]}],
        ],
    )


def _line(key, asset, person, section):
    occ = dict(
        asset=asset,
        section=section,
        node=1,
        actor_id=person["id"],
        avatar=person["key"],
        node_type="MainCityChatPlayStoryNode",
        text_field="dialogueKey",
        hide_name=False,
        is_option=False,
        is_narration=False,
    )
    return dict(
        speaker=person["name"],
        speaker_status="resolved",
        speaker_source="perform",
        source_key=key,
        perform={"occurrences": [occ]},
    )


def _item(name, proof, lines):
    return dict(
        id=name,
        kind="Chat",
        registry_only=True,
        assets=dict(F=name, M=name),
        lines=lines,
        dialogue={name: proof},
        scenes=[dict(chapter="Chapter070")],
    )


def _scenario():
    steps = {
        47: dict(id=47, chain=47, parent=9, offset=0, city_path=dict(next=[32]), city_targets=[22, 21]),
        32: dict(
            id=32,
            chain=47,
            parent=9,
            offset=1,
            city_path=dict(previous=[47]),
            city_targets=[23],
            completion=dict(
                logic="single", terms=[dict(id=15, kind=3014, arguments="ID:71|State:3", quest=71, state=3)]
            ),
            legacy=[dict(mission=71, condition=15)],
        ),
    }
    media = {"a": _item("a", _origin(), ["m", "f"]), "b": _item("b", _meet(), ["meet"])}
    actor = dict(id=3, key="Avatar_H", name="雨果")
    rows = {
        "m": _line("m", "a", _FAMILY["M"], 1),
        "f": _line("f", "a", _FAMILY["F"], 5),
        "meet": _line("meet", "b", actor, 0),
    }
    profiles = {21: _FAMILY["F"], 22: _FAMILY["M"], 23: actor}
    npcs = {
        tag: dict(npc=tag + 100, avatar=p["id"], avatar_key=p["key"], name=p["name"])
        for tag, p in profiles.items()
    }
    legacy = {
        f"object:{tag}": dict(
            owners=[32 if tag == 23 else 47], position=f"{_ZONE if tag == 23 else _BASE}_NPCPos_{tag}"
        )
        for tag in profiles
    }
    travel = dict(
        labels=[dict(id=80, label=_ZONE + "_PlayerPos_B001_AfterDialog_1", enabled=False)],
        visible=[dict(tag=tag, position=f"{_ZONE}_NPCPos_{tag}", npc=tag + 90) for tag in (31, 32)],
    )
    sources = {
        k: dict(block=2, cab="cab", sha256="0" * 64)
        for k in ("NPCSub", "AvatarBase", "MainCityQuest", "MainCityObject", "TransitionConfig")
    }
    diag = dict(legacy=dict(locations=dict(travel=travel)), data=dict(tables=sources))
    index = SimpleNamespace(steps=steps, legacy=legacy, media=media, diagnostics=diag)
    refs = {47: [dict(step=32, mission=71, slot=19)]}
    return index, rows, npcs, refs


def _run(index, rows, npcs, refs):
    return travel_links(index, rows, _FAMILY, npcs, refs, {}, index.media.values(), lambda _: set(index.steps))


def test_roles_come_from_actual_actor_and_two_different_instances_per_sibling():
    args = _scenario()
    before = deepcopy(args)
    pairs, clues = _run(*args)
    assert args == before
    assert list(pairs) == [47] and list(clues) == [32]
    pair = pairs[47]
    assert pair["following"] == 32 and pair["encounter"] == "b" and pair["context_only"]
    assert pair["targets"] == {"M": 22, "F": 21} and pair["choice"]["defer"] == [4, 0]
    assert pair["opening"]["F"]["name"] == "哲" and pair["opening"]["M"]["name"] == "铃"
    mark = clues[32][0]["actions"][0]
    assert mark["companions"]["M"] == dict(origin=22, shown=32, npc=122)
    assert [o["value"] for o in mark["departure"]["options"]] == [0, 1]
    assert mark["departure"]["variable"] == "EnterHollowQuest"
    args[0].diagnostics["legacy"]["locations"]["travel"]["labels"] = []
    assert _run(*args) == ({}, clues)


@pytest.mark.parametrize(
    "change", ["overwrite", "positive_cancel", "skip_confirm", "not_menu", "wrong_variable", "missing_exit"]
)
def test_exits_require_all_decline_paths(change):
    proof = _origin()
    groups = proof["sections"]
    if change == "overwrite":
        groups[3].append({"set": {"EnterMainQuest": 0}})
    elif change == "positive_cancel":
        groups[2][0]["confirm"][1] = [3, 0]
    elif change == "skip_confirm":
        groups[1][2]["options"][0][1] = [3, 0]
    elif change == "not_menu":
        groups[1][2]["options"][1][0] = "yes"
    elif change == "wrong_variable":
        groups[3][0] = {"set": {"Other": 1}}
    else:
        proof["city_marks"] = []
    assert _confirmation(proof) is None


@pytest.mark.parametrize(
    "change",
    [
        "actor",
        "same_npc",
        "different_area",
        "path",
        "other_parent",
        "two_meetings",
        "reference",
        "mission",
        "ambiguous_owner",
    ],
)
def test_duplicate_mismatched_or_unrelated_meeting_must_not_be_placed(change):
    index, rows, npcs, refs = _scenario()
    if change == "actor":
        rows["meet"]["speaker"] = "别人"
    elif change == "same_npc":
        index.diagnostics["legacy"]["locations"]["travel"]["visible"][1]["npc"] = 121
    elif change == "different_area":
        index.legacy["object:23"]["position"] = _BASE + "_NPCPos_23"
    elif change == "path":
        index.steps[32]["city_path"]["previous"].append(8)
    elif change == "other_parent":
        index.steps[32]["parent"] = 12
    elif change == "two_meetings":
        index.media["c"] = {**index.media["b"], "id": "c"}
    elif change == "reference":
        refs[47][0]["mission"] = 72
    elif change == "mission":
        index.steps[32]["completion"]["terms"][0]["state"] = 1
    else:
        index.legacy["object:21"]["owners"].append(9)
    assert _run(index, rows, npcs, refs) == ({}, {})


@pytest.mark.parametrize("change", ["speaker", "duplicate", "other_area"])
def test_conflicting_origin_does_not_invalidate_independent_meeting(change):
    args = _scenario()
    index, rows, *_ = args
    if change == "speaker":
        rows["f"]["speaker"] = "铃"
    elif change == "duplicate":
        index.media["c"] = {**index.media["a"], "id": "c"}
    else:
        index.diagnostics["legacy"]["locations"]["travel"]["labels"][0]["label"] = (
            _BASE + "_PlayerPos_B001_AfterDialog_1"
        )
    pairs, clues = _run(*args)
    assert not pairs and list(clues) == [32]


@pytest.mark.parametrize("change", ["enabled", "duplicate", "other_tag", "moved", "missing_source", "active"])
def test_offline_recheck_rejects_bad_travel_records(change):
    index, *_ = _scenario()
    doc = index.diagnostics["legacy"]["locations"]["travel"]
    if change == "enabled":
        doc["labels"][0]["enabled"] = True
    elif change == "duplicate":
        doc["visible"].append(doc["visible"][0])
    elif change == "other_tag":
        doc["visible"][0]["position"] = _ZONE + "_NPCPos_7"
    elif change == "moved":
        doc["visible"][0]["position"] = _BASE + "_NPCPos_31"
    elif change == "missing_source":
        del index.diagnostics["data"]["tables"]["MainCityQuest"]
    else:
        index.legacy["transition:80"] = {"position": "x"}
    with pytest.raises(ValueError):
        travel_sources(index)
