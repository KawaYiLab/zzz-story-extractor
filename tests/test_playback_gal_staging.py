"""GalGame backdrops and actors provide context only at verified script addresses."""

from types import SimpleNamespace

import pytest

from zzz_story.odin import Entry, Node
from zzz_story.playback.dialogue_graph import control_graph
from zzz_story.playback.gal_city import _crowd, _visit
from zzz_story.playback.gal_staging import entrances_at, stage_text
from zzz_story.sources.gal_staging import entrances


def _image(place):
    return f"UI/Sprite/A1DynamicLoad/Galgame/FullScreen/UnPacker/{place}/Galgame_{place}_Cam01_01.png"


def _node(kind, **attrs):
    return Node("Test." + kind + ", Game", 1, [Entry(k, v) for k, v in attrs.items()])


def _actors(*actors):
    array = Node("Actions", 2, [Entry(None, list(actors))])
    return _node("GalActionPlayNode", sectionIdx=0, subSectionIdx=0, actionList=array)


def _enter(i, slot, zone="Street", *, city=True, kind="GalGameNPCEnterAction"):
    return _node(kind, actorId=i, location=slot, backgroundKey=_image(zone), useMainCityTimeBackGround=city)


def _cue(at=(0, 0), zone="Street", actors=(7, 1)):
    return dict(
        at=list(at),
        background=_image(zone),
        city_time=zone != "Studio",
        actors=[dict(id=v, slot=n) for n, v in enumerate(actors)],
    )


def test_actor_entrance_requires_a_single_consistent_backdrop_and_typed_actors():
    actor = _enter(7, 0)
    assert entrances([[_actors(actor, _enter(1, 1))]]) == [_cue()]
    for other in (
        _enter(1, 1, "Port"),
        _enter(1, 0),
        _enter(1, 1, city=False),
        _enter(True, 1),
        _enter(1, 1, kind="GalGameNPCFadeAction"),
        _enter(1, 1, "../Street"),
        _enter(1, 1, city=1),
    ):
        assert not entrances([[_actors(actor, other)]])
    assert not entrances([[_actors(_enter(7, 0, "Studio", city=False))]])
    assert not entrances([[_node("Other"), _actors(actor)]])
    assert not entrances([[_node("GalActionPlayNode", sectionIdx=0, subSectionIdx=0, actionList="bad")]])


def _at(parts, cues, side="F"):
    nodes, links = control_graph(parts, side)
    return entrances_at({"kind": "GalGame"}, {"gal_staging": cues}, nodes, links)


def test_follow_gender_jumps_to_the_actual_shared_text_but_do_not_cross_player_choice_joins():
    sections = [
        [{"gender": {"M": [1, 0], "F": [2, 0]}}],
        [{"say": []}, {"say": ["hello"]}],
        [{"say": []}, {"jump": [1, 1]}],
    ]
    cues = [_cue((1, 0)), _cue((2, 0), actors=(7, 2))]
    assert _at(sections, cues, "F") == {(1, 1): cues[1]}
    assert _at(sections, cues, "M") == {(1, 1): cues[0]}
    sections[0] = [{"options": [["a", [1, 0]], ["b", [2, 0]]]}]
    assert not _at(sections, cues)
    assert not _at(sections, cues[:1])
    assert stage_text(cues[0], False) == "登场背景 · 六分街"
    assert _image("Street") in stage_text(cues[0], True)


@pytest.mark.parametrize("change", ["source", "addr", "actor", "slot", "name", "kind", "copy", "clock"])
def test_offline_recheck_rejects_changed_or_duplicated_staging(change):
    mark = _cue()
    cues = [mark]
    item = dict(kind="GalGame")
    if change == "source":
        mark["background"] = "other/Street/b.png"
    elif change == "addr":
        mark["at"] = [0, 1]
    elif change == "actor":
        mark["actors"][0]["id"] = 0
    elif change == "slot":
        mark["actors"][0]["slot"] = 1
    elif change == "name":
        mark["background"] = _image("Street").replace(".png", "_fake")
    elif change == "kind":
        item["kind"] = "Chat"
    elif change == "copy":
        cues.append(mark)
    else:
        mark["city_time"] = False
    with pytest.raises(ValueError):
        entrances_at(item, dict(gal_staging=cues), *control_graph([[{"say": []}, {"say": ["speech"]}]], "M"))


def _line(name, actor, pos, alias=None, stage=None):
    addresses = dict(
        asset="asset",
        section=0,
        node=pos,
        node_type="GalPlayStoryNode",
        text_field="dialogueKey",
        actor_id=actor,
        is_option=False,
        is_narration=False,
        hide_name=False,
        voice_keys=[f"GalGame_Chapter02_{alias}_12_01"] if alias else [],
    )
    row = dict(
        speaker=name,
        speaker_status="resolved",
        speaker_source="perform",
        perform=dict(occurrences=[addresses]),
        _address=(0, pos),
    )
    if stage:
        row["_stage"] = stage
    return row


def _location(place, tag):
    return f"Main_Chapter02_{place}_NPCPos_{tag}"


def _link(k, tag):
    return {
        k: [
            dict(
                media="chat",
                actions=[dict(action="hide", value=tag, conditional=[], nodes={"F": [[0, 0]], "M": [[0, 0]]})],
            )
        ]
    }


@pytest.mark.parametrize(
    "mismatch", [None, "shared", "nonreciprocal", "moved", "actor", "gender", "hidden", "wrong_room"]
)
def test_visit_must_have_two_distinct_local_objects_and_the_same_visitor_on_both_routes(mismatch):
    npc = dict(name="来客", avatar=7)
    roles = {"M": {"id": 2}, "F": {"id": 1}}
    obj = dict(owners=[8], npc=npc, position=_location("Workshop", 42))
    index = SimpleNamespace(
        steps={
            11: dict(city_path=dict(next=[8]), chain=1, parent=1, offset=1),
            8: dict(city_path=dict(previous=[11]), chain=1, parent=1, offset=2, city_targets=[42]),
        },
        legacy={"object:42": obj},
    )
    lines = {
        s: [
            _line("来客", 7, 1, stage=_cue(actors=(7, t))),
            _line("来客", 7, 9, stage=_cue((0, 8), "Studio", (1, 2, 7))),
        ]
        for s, t in [("F", 2), ("M", 1)]
    }
    link = _link(8, 42)
    if mismatch == "shared":
        obj["owners"].append(9)
    elif mismatch == "nonreciprocal":
        index.steps[8]["city_path"]["previous"] = []
    elif mismatch == "moved":
        obj["position"] = _location("Street", 42)
    elif mismatch == "actor":
        lines["F"][0]["speaker"] = "另一人"
    elif mismatch == "gender":
        lines["F"][0]["_stage"]["actors"][1]["id"] = 1
    elif mismatch == "hidden":
        link[8][0]["actions"][0]["conditional"] = ["M"]
    elif mismatch == "wrong_room":
        lines["M"][1]["_stage"]["background"] = _image("Port")
    match = _visit(index, 11, 41, "Main_Chapter02_Street", lines, "asset", npc, roles, link)
    assert bool(match) == (mismatch is None)


@pytest.mark.parametrize(
    "mismatch", [None, "same", "duplicate", "late", "voice", "invisible", "target", "untimed"]
)
def test_crowd_requires_two_named_extras_and_target_hidden_together(mismatch):
    actors = [
        dict(name=label, tag=tag, position=_location("Street", tag), gal="GalNPC" + alias)
        for label, tag, alias in [("甲", 15, "First"), ("乙", 16, "Second")]
    ]
    proof = {"city_marks": [[0, 0, "hide", k] for k in (14, 15, 16)]}
    index = SimpleNamespace(media={"chat": dict(kind="Chat", dialogue={"asset": proof})})
    npc = dict(name="客人", avatar=7)
    lines = {
        s: [_line("甲", 1, 1, "First", _cue()), _line("客人", 7, 2), _line("乙", 2, 3, "Second")]
        for s in ("F", "M")
    }
    link = _link(9, 14)
    if mismatch == "same":
        actors[1]["name"] = "甲"
    elif mismatch == "duplicate":
        link[9].append(link[9][0])
    elif mismatch == "late":
        proof["city_marks"][-1][1] = 1
    elif mismatch == "voice":
        lines["M"][-1]["perform"]["occurrences"][0]["voice_keys"] = ["GalGame_Chapter03_Second_12_01"]
    elif mismatch == "invisible":
        lines["F"][-1]["perform"]["occurrences"][0]["hide_name"] = True
    elif mismatch == "target":
        lines["F"][0]["_stage"]["actors"][0]["id"] = 2
    elif mismatch == "untimed":
        link[9][0]["actions"][0]["conditional"] = ["F"]
    match = _crowd(index, 9, 14, "Main_Chapter02_Street", lines, "asset", npc, actors, link, "Chapter02")
    assert bool(match) == (mismatch is None)
