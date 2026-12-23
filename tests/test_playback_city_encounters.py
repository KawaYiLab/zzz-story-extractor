"""A task pair may be a lookup range without being a call or a linear sequence."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.playback.city_effects import actions_for
from zzz_story.playback.city_encounters import comparisons
from zzz_story.playback.outcomes import choices_for_nodes

A, B, C = 5000120, 5000100, 5000130
SCOPE = {"Chapter01": {A, B}}


def example():
    proof = dict(
        sections=[
            [{"say": []}, {"say": []}, {"say": ["x"]}, {"options": [["wait", [1, 0]], ["go", [2, 0]]]}],
            [{"set": {"answer": 1}}],
            [{"set": {"answer": 0}}, {"say": []}],
            [{"set": {"answer": 5}}],
        ],
        city_actor=dict(object=25, slot=0, name_key="actor", look=1, speech=2, speaker=0, source_key="x"),
        city_marks=[[0, 0, "enter", 25], [0, 1, "look", 25], [2, 1, "exit", 91]],
    )
    chat = dict(
        kind="Chat",
        registry_only=True,
        assets={"F": "a", "M": "b"},
        scenes=[{"chapter": "Chapter01"}],
        dialogue={"a": proof, "b": deepcopy(proof)},
    )
    rule = {"logic": "single", "terms": [{"kind": 3014, "id": 3, "quest": 21, "state": 3}]}
    return SimpleNamespace(
        steps={
            A: dict(parent=5, chain=9, offset=1, city_path={"next": [B]}, city_targets=[25]),
            B: dict(
                parent=5,
                chain=9,
                offset=2,
                city_path={"previous": [A]},
                city_targets=[25],
                completion=rule,
                legacy=[dict(recording=21, condition=3)],
            ),
        },
        legacy={"object:25": dict(owners=[B, A], position="Here_Quest5000120")},
        media={"p": chat},
        episodes={21: {"name": "片段"}},
    )


def test_encounter_keeps_unknown_trigger_and_uses_the_actual_exit_not_the_value():
    index = example()
    before = deepcopy(index)
    groups = comparisons(index, scope=SCOPE)
    assert groups[A] == groups[B]
    item = groups[A][0]
    assert item["steps"] == [A, B] and item["recording"] == 21
    assert item["options"]["F"]["exit_branch"] == 1
    assert item["options"]["M"]["values"] == [1, 0]
    assert index == before
    assert not comparisons(index, scope={"Chapter01": {B}})
    assert not comparisons(index, scope=SCOPE, focus=C)
    assert not comparisons(index, scope=SCOPE, tokens=[])
    assert not comparisons(index, scope={"Chapter02": {A, B}})


def test_adjacent_target_name_is_only_a_comparison_with_an_independent_recording_gate():
    index = example()
    index.steps[A]["city_targets"] = [37]
    index.legacy["object:25"]["owners"] = [B]
    assert comparisons(index, scope=SCOPE)[A][0]["relation"] == "previous_position"
    index.steps[B]["completion"]["terms"][0]["state"] = 1
    assert not comparisons(index, scope=SCOPE)


@pytest.mark.parametrize(
    "fault",
    (
        "extra_owner",
        "fork",
        "mismatch",
        "unrelated",
        "other_chapter",
        "gap",
        "unbound",
        "different_keys",
        "different_transition",
        "different_speaker",
        "already_placed",
    ),
)
def test_ambiguous_encounter_is_dropped(fault):
    index = example()
    actor = index.legacy["object:25"]
    item = index.media["p"]
    proof = item["dialogue"]["a"]
    if fault == "extra_owner":
        actor["owners"].append(C)
    elif fault == "fork":
        index.steps[A]["city_path"]["next"].append(C)
    elif fault == "mismatch":
        index.steps[B]["city_path"]["previous"] = []
    elif fault == "unrelated":
        actor["position"] = "Here_Quest5000130"
    elif fault == "other_chapter":
        index.steps[B]["parent"] = 2
    elif fault == "gap":
        index.steps[B]["offset"] = 5
    elif fault == "unbound":
        proof["sections"][0][-1]["options"][1][1] = [-1, -1]
    elif fault == "different_keys":
        proof["sections"][1] = [{"set": {"other": 1}}]
    elif fault == "different_transition":
        proof["city_marks"][-1][-1] = 92
    elif fault == "different_speaker":
        proof["city_actor"]["speaker"] = 321
    else:
        item["registry_only"] = False
    assert not comparisons(index, scope=SCOPE)


def test_speaker_discrepancy_is_explicit_and_requires_additional_matches():
    index = example()
    index.steps[A]["city_targets"] = [37]
    index.legacy["object:25"]["owners"] = [B]
    item = index.media["p"]
    item["catalog_chapter"] = "Chapter01"
    item["dialogue"]["a"]["city_actor"]["speaker"] = 99
    item["dialogue"]["b"]["city_actor"]["speaker"] = 25
    item["dialogue"]["a"]["sections"][1].append({"say": ["later"]})
    result = comparisons(index, scope=SCOPE)
    assert result[B][0]["speaker_conflict"] == {"M": 25, "F": 99}
    item["dialogue"]["a"]["sections"][0][-1]["options"][1][0] = "other"
    assert not comparisons(index, scope=SCOPE)


def test_exits_and_writes_stay_per_route_and_discard_unreachable_actions():
    item = example().media["p"]
    item["dialogue"]["b"]["city_marks"].pop()
    assert [a["kind"] for a in actions_for(item, "M")] == ["write", "write"]
    events = list(actions_for(item, "F"))
    assert [a["kind"] for a in events] == ["write", "write", "exit"]
    assert events[2]["paths"] == events[1]["paths"] != events[0]["paths"]
    assert events[2]["transition"] == 91
    script = item["dialogue"]["a"]
    assert choices_for_nodes(script, "F", [[2, 1]], avoid=True) == ((((0, 3), 0),),)
    assert choices_for_nodes(script, "F", [[0, 0]], avoid=True) == ()


def test_exit_requires_both_an_option_and_confirmation():
    proof = {
        "sections": [
            [{"options": [["later", [1, 0]], ["yes", [2, 0]]]}],
            [{"say": ["bye"]}],
            [{"confirm": [[3, 0], [1, 0]]}],
            [{"say": []}],
        ]
    }
    assert choices_for_nodes(proof, "M", [[3, 0]]) == ((((0, 0), 1), ((2, 0), 0)),)
    assert choices_for_nodes(proof, "M", [[3, 0]], avoid=True) == ((((0, 0), 0),), (((0, 0), 1), ((2, 0), 1)))
