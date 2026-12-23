"""A repair result can be proved without claiming a quest or an automatic continuation."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.playback.city_games import (
    game_labels,
    game_opening,
    interaction_calls,
    result_writes,
)
from zzz_story.playback.city_repairs import repair_pairs
from zzz_story.playback.recovery import check_recovered, extend_media, recover
from zzz_story.speakers import SpeakerInfo, SpeakerStats, _index_from_speakers
from zzz_story.textmap import TextMap

_STEM = "PasserBy_Chat_Chapter04_11"
_PATH = f"Data/ScriptConfig/Perform/Data/Chat/PasserBy/{_STEM}.asset"
_KEY = _STEM + "_01"


def _proof():
    return {
        "sections": [
            [{"say": [_KEY]}, {"ui": [[2, 0], [1, 0]]}],
            [{"say": ["shared"]}, {"set": {"GameCompleted": 1}}],
            [{"set": {"GameCompleted": 0}}],
        ],
        "city_ui": [dict(at=[0, 1], kind="game", npc=4, game=9, store=1, config={"type": 1, "level": 2})],
        "city_marks": [[1, 0, "hide", 4], [1, 0, "show", 5]],
    }


def _source():
    item = dict(
        id="perform:11", kind="Chat", binding="perform_asset", assets={"M": _PATH, "F": _PATH}, lines=["old"]
    )
    kind = "MainCityChatPlayStoryNode"
    occ = dict(
        asset=_PATH,
        section=0,
        node=0,
        node_type=kind,
        parent_node_type=kind,
        text_field="dialogueKey",
        avatar="Common_MainCharacterName",
        actor_id=0,
        is_option=False,
        is_narration=False,
        hide_name=False,
    )
    link = dict(assets=[_PATH], sides=["F", "M"], occurrences=[occ], is_option=False, is_narration=False)
    return item, link


def test_game_uses_explicit_write_and_delayed_success_not_pin_number():
    script = _proof()
    game = script["city_ui"][0]
    assert result_writes(script, game) == ((2, 0, 0), (1, 1, 1))
    assert game_labels(script, game) == ("小游戏未完成", "小游戏完成")
    item, link = _source()
    evidence = {_PATH: script}
    assert game_opening(item, evidence, _KEY, link)
    speakers = _index_from_speakers(
        {_KEY: SpeakerInfo("{M#哲}{F#铃}", "Common_MainCharacterName", 0.98, "perform", False, perform=link)},
        {_KEY},
        SpeakerStats(),
    )
    rows = recover(item, evidence, {"shared"}, speakers, TextMap({_KEY: "帮它修好吧。"}, "CHS"), 0, game=True)
    assert len(rows) == 2 and {r["source_key"] for r in rows} == {_KEY}
    assert {r["speaker"] for r in rows} == {"哲", "铃"}
    item.update(extend_media(item, rows), dialogue=evidence)
    diagnostics = {"dialogue": {"recovered": [v["line_id"] for v in rows]}}
    check_recovered({item["id"]: item}, diagnostics, rows)
    script["city_marks"][0][-1] = 3
    with pytest.raises(ValueError):
        check_recovered({item["id"]: item}, diagnostics, rows)


@pytest.mark.parametrize("bad", ["same", "jump", "duplicate", "enter", "missing", "bool", "both"])
def test_game_rejects_ambiguous_or_nonterminal_outcomes(bad):
    script = _proof()
    parts = script["sections"]
    if bad == "same":
        parts[2][0]["set"]["GameCompleted"] = 1
    elif bad == "jump":
        parts[1].append({"jump": [2, 0]})
    elif bad == "duplicate":
        parts[1].append({"set": {"GameCompleted": 1}})
    elif bad == "enter":
        parts[0][1]["ui"][1] = [1, 1]
    elif bad == "missing":
        parts[1].pop()
    elif bad == "bool":
        parts[2][0]["set"]["GameCompleted"] = False
    else:
        parts[0][1]["ui"] = [[1, 0], [1, 0]]
    assert not game_labels(script, script["city_ui"][0])
    item, link = _source()
    assert not game_opening(item, {_PATH: script}, _KEY, link)


def test_recovery_needs_actual_bound_interaction_and_protagonist_prompt():
    binding = dict(
        call="StartChatNew",
        argument="ChatId",
        variable="ChatPerformID",
        media="perform:11",
        node=8,
        paths=[dict(event="Interact_OnInteracting", nodes=[2, 8])],
    )
    index = SimpleNamespace(flows={"g": {"member_bindings": [binding]}})
    assert interaction_calls(index) == {"perform:11"}
    for field in ("call", "argument", "variable", "node"):
        bad = SimpleNamespace(flows={"g": {"member_bindings": [{**binding, field: 0}]}})
        assert not interaction_calls(bad)
    binding["paths"][0]["event"] = "Enter"
    assert not interaction_calls(index)
    item, link = _source()
    for attr, value in (("hide_name", True), ("actor_id", 4), ("avatar", "other"), ("node", 1)):
        tampered = deepcopy(link)
        tampered["occurrences"][0][attr] = value
        assert not game_opening(item, {_PATH: _proof()}, _KEY, tampered)
    assert not game_opening({**item, "registry_only": True}, {_PATH: _proof()}, _KEY, link)


def _dialogue(proof):
    return dict(
        kind="Chat",
        registry_only=True,
        assets={"F": "f", "M": "m"},
        scenes=[{"chapter": "Chapter02"}],
        dialogue={"f": proof, "m": deepcopy(proof)},
    )


def _pair():
    return {
        "a": _dialogue(_proof()),
        "b": _dialogue({"sections": [[{"say": []}, {"say": ["thanks"]}]], "city_marks": [[0, 0, "look", 5]]}),
    }


def test_match_entire_success_group_without_creating_a_call():
    media = _pair()
    for p in media["a"]["dialogue"].values():
        p["city_marks"].extend([[1, 0, "show", 7], [1, 0, "hide", 6]])
    assert not repair_pairs(media)
    for p in media["b"]["dialogue"].values():
        p["city_marks"].append([0, 0, "look", 7])
    original = deepcopy(media)
    pair = repair_pairs(media)["a"]
    assert pair["media"] == "b" and pair["shown"] == [5, 7] and pair["context_only"]
    assert pair["look"]["M"] == pair["look"]["F"]
    assert media == original


@pytest.mark.parametrize(
    "reason", ["other_side", "late", "wrong_arm", "wrong_npc", "ambiguous", "producer", "other_chapter"]
)
def test_repair_reply_requires_both_openings_and_unique_visible_objects(reason):
    media = _pair()
    assert repair_pairs(media)["a"]["media"] == "b"
    opening = media["b"]["dialogue"]["f"]
    game = media["a"]["dialogue"]["m"]
    if reason == "other_side":
        del opening["city_marks"]
    elif reason == "late":
        opening["city_marks"][0][1] = 1
    elif reason == "wrong_arm":
        game["city_marks"][1][0] = 2
    elif reason == "wrong_npc":
        game["city_ui"][0]["npc"] = 77
    elif reason == "other_chapter":
        media["b"]["scenes"][0]["chapter"] = "Chapter03"
    else:
        media["other"] = deepcopy(media["b" if reason == "ambiguous" else "a"])
    assert not repair_pairs(media)
