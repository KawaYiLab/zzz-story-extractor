"""City positions can locate related dialogue but never establish that it played."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.odin import Entry, Node
from zzz_story.playback.legacy_city import (
    actor_candidate,
    chat_candidates,
    commission_references,
    location_links,
    sibling_candidate,
    verify_locations,
)
from zzz_story.playback.plan import Chapter
from zzz_story.playback.reverse import references
from zzz_story.sources.city_positions import (
    check_profiles,
    city_marks,
    load_locations,
    opening_actor,
)
from zzz_story.sources.rescue_chat import rescue_actor

POS = "Workshop_PlayerPos_Chapter040_4040101_1"


def _node(kind, **values):
    return Node("Game." + kind + ", Game", 1, [Entry(k, v) for k, v in values.items()])


def _seq(*nodes):
    return Node("List", 1, [Entry(None, list(nodes))])


def test_rescue_speaker_requires_one_continuous_actor_in_the_same_slot():
    key = "TGS_Chat10_01"
    name = key + "_Name01"
    enter = _node("MainCityChatNPCEnterAction", avatarId=7, location=2, avatarName=name)
    start = _node("MainCityChatActionPlayNode", actionList=_seq(enter))
    spoken = dict(avatarId=7, npcLocation=2, dialogueKey=key)
    line = _node("MainCityChatPlayStoryNode", **spoken)
    text = {name: "学生"}
    assert rescue_actor([[start, line]], text)["lines"] == [[0, 1, key]]
    for changes in (
        {"avatarId": 8},
        {"npcLocation": 3},
        {"avatarName": "other"},
        {"dialogueKey": "TGS_Chat19_02"},
    ):
        other = _node("MainCityChatPlayStoryNode", **{**spoken, **changes})
        assert not rescue_actor([[start, line], [other]], text)
    assert not rescue_actor([[start, line, start, line]], text)
    assert not rescue_actor([[start, line]], {})


def _chat(sections, marks, chapter="Chapter040"):
    return {
        "kind": "Chat",
        "scenes": [{"chapter": chapter}],
        "registry_only": True,
        "assets": {"M": "wise", "F": "belle"},
        "dialogue": {k: {"sections": sections, "city_marks": deepcopy(marks)} for k in ("wise", "belle")},
    }


def test_reverse_lookup_keeps_the_bedroom_and_source_on_the_selected_route():
    item = _chat([], [])
    mark = {"position": "Room_StoreNPC_BedMale", "alternate": "Room_StoreNPC_BedFemale"}
    step = {"city_clues": [{"media": "perform:1", "actions": [mark]}]}
    index = SimpleNamespace(media={"perform:1": item}, steps={8: step})

    def report(side):
        return "\n".join(references(index, "perform:1", str, side, True, set()))

    for side, key, path, opposite, other in (
        ("F", "alternate", "belle", "position", "wise"),
        ("M", "position", "wise", "alternate", "belle"),
    ):
        page = report(side)
        assert mark[key] in page and path in page
        assert mark[opposite] not in page and other not in page
    assert all(name in report(None) for name in [*mark.values(), "belle", "wise"])


def test_marks_read_only_enabled_typed_operations():
    params = _seq(
        _node("TagBoolPair", TagID=89, IsVisible=True),
        _node("TagBoolPair", TagID=12, IsVisible=False),
        _node("TagBoolPair", TagID=5, IsVisible=1),
    )
    cfg = dict(TransformKey=POS, TransitionID=555, Params=params)
    nodes = [
        _node(
            "MainCityChatTransitionWithActionsNode",
            Cfg=_node("TransitionWithActionsCfg", SetTagVisible=True, SetPlayerTransform=True, **cfg),
        ),
        _node(
            "MainCityChatTransitionWithActionsNode",
            Cfg=_node("TransitionWithActionsCfg", SetTagVisible=False, SetPlayerTransform=False, **cfg),
        ),
        _node(
            "MainCityChatTransitionWithActionsNode",
            Cfg=_node("TransitionWithActionsCfg", SetPlayerTransform=True, OutOfValidScenePosition=True, **cfg),
        ),
        _node("MainCityChatLookIKNode", AvatarID=890, Enable=False),
        _node("MainCityChatActionPlayNode", actionList=_seq(_node("MainCityChatNPCEnterAction", avatarId=72))),
        _node("MainCityChatPlayStoryNode", avatarId=72, dialogueKey="story"),
        _node("MainCityChatPlayStoryNode", avatarId=890, dialogueKey="other"),
        _node("MainCityChatSetExitChatTransitionNode", TransitionID=88),
    ]
    assert city_marks([nodes]) == [
        [0, 0, "position", POS],
        [0, 0, "show", 89],
        [0, 0, "hide", 12],
        [0, 4, "enter", 72],
        [0, 5, "speaker", 72],
        [0, 7, "exit", 88],
    ]


def test_city_actor_needs_a_unique_task_and_independent_voice_on_both_routes():
    obj = {"object:11": {"owners": [4040101], "position": "Street_NPCPos_Quest4040101"}}
    item = _chat([[{"say": []}, {"say": ["line"]}]], [[0, 0, "look", 11], [0, 1, "speaker", 11]])
    assert chat_candidates(item, obj)[4040101][0]["speakers"] == {"F": [[0, 1]], "M": [[0, 1]]}
    obj["object:11"]["owners"].append(700)
    assert not chat_candidates(item, obj)
    obj["object:11"]["owners"] = [4040102]
    assert not chat_candidates(item, obj)
    obj["object:11"]["owners"] = [4040101]
    item["dialogue"]["wise"]["city_marks"].pop()
    assert not chat_candidates(item, obj)


def test_city_exit_needs_both_routes_and_is_still_conditional():
    sections = [
        [{"options": [["go", [1, 0]], ["later", [3, 0]]]}],
        [{"confirm": [[2, 0], [3, 0]]}],
        [{"say": []}],
        [{"say": ["wait"]}],
        [{"say": []}],
    ]
    item = _chat(sections, [[2, 0, "exit", 71], [4, 0, "exit", 72]])
    transitions = {"transition:71": {"position": POS}, "transition:72": {"position": POS}}
    assert chat_candidates(item, transitions)[4040101] == [
        {
            "action": "exit",
            "value": 71,
            "position": POS,
            "conditional": ["M", "F"],
            "nodes": {"M": [[2, 0]], "F": [[2, 0]]},
        }
    ]
    copy = deepcopy(item)
    copy["dialogue"]["belle"]["city_marks"] = []
    assert not chat_candidates(copy, transitions)
    for p in ("Workshop_4040101", POS + "_extra", POS.replace("040", "0400", 1)):
        assert not chat_candidates(item, {"transition:71": {"position": p}})
    item["dialogue"]["wise"]["city_marks"][0][0] = 0
    with pytest.raises(ValueError, match="主城动作"):
        chat_candidates(item, transitions)


def test_location_links_cannot_supply_their_own_chapter_or_change_an_event(monkeypatch):
    item = _chat([[{"say": []}]], [[0, 0, "position", POS]], "Chapter04")
    step = {"legacy": [{"mission": 3}], "subquests": []}
    index = SimpleNamespace(steps={4040101: step}, media={"x": item}, legacy={})
    monkeypatch.setattr("zzz_story.playback.legacy_city.chapter_plan", lambda *_: Chapter([], [], []))
    assert not location_links(index)
    monkeypatch.setattr("zzz_story.playback.legacy_city.chapter_plan", lambda *_: Chapter([[4040101]], [], []))
    clues = location_links(index)[4040101]
    assert clues[0]["media"] == "x" and "city_events" not in step
    step["city_clues"] = clues
    verify_locations(index)
    clues[0]["actions"][0]["position"] = "假站位"
    with pytest.raises(ValueError, match="city_clues"):
        verify_locations(index)


def test_city_transition_requires_the_same_unambiguous_target_on_both_routes(monkeypatch):
    key = 4170214
    point = "Main_S2-CH07_Street_PlayerPos_4170214__2"
    marks = [[0, 0, "position", point], [0, 0, "hide", 17], [0, 1, "hide", 17]]
    item = _chat([[{"say": []}, {"say": []}]], marks, "Chapter170")
    item.update(binding="perform_asset", id="perform:1")
    step = dict(parent=41702, subquests=[], city_path=dict(label_key=f"QuestTarget_{key}"), city_targets=[17])
    obj = dict(position="Main_S2-CH07_Street_NPCPos_17", owners=[key])
    meta = dict(cast_version=2)
    index = SimpleNamespace(
        steps={key: step}, media={item["id"]: item}, legacy={"object:17": obj},
        diagnostics=dict(legacy=dict(locations=meta)),
    )
    plan = Chapter([[key]], [], [])
    monkeypatch.setattr("zzz_story.playback.legacy_city.chapter_plan", lambda *_: plan)

    def links():
        return location_links(index, staging=True)

    assert not location_links(index)
    step["city_clues"] = links()[key]
    clue, = step["city_clues"]
    assert clue["context_only"] and not clue["trigger_verified"] and "city_events" not in step
    assert [m["value"] for m in clue["actions"]] == [point, 17]
    assert all(mark["nodes"] == {"M": [[0, 0]], "F": [[0, 0]]} for mark in clue["actions"])
    verify_locations(index)
    clue["trigger_verified"] = True
    with pytest.raises(ValueError, match="city_clues"):
        verify_locations(index)
    del step["city_clues"]
    meta["cast_version"] = 1
    verify_locations(index)
    belle = item["dialogue"]["belle"]["city_marks"]
    for bad in (belle[1:], [belle[0], belle[2]], [*belle, [0, 1, "position", point.replace("214", "215")]]):
        item["dialogue"]["belle"]["city_marks"] = bad
        assert not links()
    item["dialogue"]["belle"]["city_marks"] = belle
    obj["owners"].append(4170215)
    assert not links()
    obj["owners"].pop()
    step["city_targets"].append(18)
    assert not links()
    index.legacy[f"objective:{key}"] = dict(count=2, targets=[17, 18])
    assert links()
    plan.tracks.clear()
    plan.independent.append(key)
    assert not links()


def test_commission_reference_requires_immediate_same_chain_and_parent():
    step = {"chain": 8, "offset": 0, "parent": 1}
    target = {"chain": 8, "offset": 1, "parent": 1, "legacy": [{"mission": 37, "condition": 53}]}
    index = SimpleNamespace(steps={8: step, 4: target}, legacy={"mention:8": {"fields": [[19, 37], [20, 38]]}})
    assert commission_references(index) == {8: [{"mission": 37, "step": 4, "slot": 19}]}
    assert "legacy" not in step
    for field in ("chain", "offset", "parent"):
        index.steps[4] = {**target, field: 2}
        assert not commission_references(index)


def test_loading_optional_positions_does_not_erase_legacy_on_invalid_table():
    asset = SimpleNamespace(data=b"\x00")
    source = SimpleNamespace(tables={"MainCityObject": asset})
    index = SimpleNamespace(media={}, legacy={"mission:1": {}}, steps={}, diagnostics={"legacy": {}})
    load_locations(source, index)
    assert index.legacy == {"mission:1": {}}
    assert index.diagnostics["legacy"]["locations"]["status"] == "unavailable"


def _actor_group(tag=27, speaker=82, name="Avatar_Test", slot=0):
    return [
        _node(
            "MainCityChatActionPlayNode",
            actionList=_seq(_node("MainCityChatNPCEnterAction", avatarId=tag, avatarName=name, location=0)),
        ),
        _node("MainCityChatLookIKNode", AvatarID=tag, Enable=True),
        _node(
            "MainCityChatPlayStoryNode", avatarId=speaker, avatarName=name, npcLocation=slot, dialogueKey="line"
        ),
    ]


def _opening_chat(tag=27, name="Avatar_Test"):
    group = _actor_group(tag, name=name)
    item = _chat([[{"say": []}, {"say": []}, {"say": ["line"]}]], city_marks([group]))
    item["id"] = "perform:140"
    for proof in item["dialogue"].values():
        proof["city_actor"] = opening_actor(group)
    return item


def test_opening_distinguishes_actor_object_and_avatar():
    item = _opening_chat()
    objects = {"object:27": {"owners": [17], "position": "Workshop_NPC_Pos"}}
    key, match = actor_candidate(item, objects, {})
    assert key == 17 and match["speaker"] == 82 and match["value"] == 27
    assert match["nodes"]["M"] == [[0, 0], [0, 1], [0, 2]]
    item["dialogue"]["belle"]["city_actor"]["name_key"] = "Other"
    assert not actor_candidate(item, objects, {})
    assert not opening_actor(_actor_group(slot=2))
    group = _actor_group()
    group[1] = _node("MainCityChatLookIKNode", AvatarID=90, Enable=True)
    assert not opening_actor(group)
    group = _actor_group()
    group[0] = _node(
        "MainCityChatActionPlayNode",
        actionList=_seq(
            _node("MainCityChatNPCEnterAction", avatarId=27, avatarName="Avatar_Test", location=0),
            _node("MainCityChatNPCEnterAction", avatarId=31, avatarName="Avatar_Test", location=0),
        ),
    )
    assert not opening_actor(group)
    item = _opening_chat()
    item["dialogue"]["wise"]["city_actor"]["source_key"] = "other"
    with pytest.raises(ValueError, match="发言"):
        actor_candidate(item, objects, {})


def test_legacy_speech_rename_needs_a_matching_objective_and_a_position_specific_to_that_step():
    old, line = "Chat_Chapter02_45_Name1", "Chat_Chapter02_03_Name01"
    group = _actor_group(27, speaker=0, name=old)
    group[-1] = _actor_group(27, speaker=0, name=line)[-1]
    assert not opening_actor(group)
    assert not opening_actor(group, {old: "甲", line: "乙"})
    actor = opening_actor(group, {old: "甲", line: "甲"})
    assert actor["speech_name_key"] == line and actor["display_name"] == "甲"
    item = _opening_chat()
    item.update(catalog_chapter="Chapter02", scenes=[])
    for proof in item["dialogue"].values():
        proof["city_actor"] = deepcopy(actor)
    objects = {
        "object:27": {"position": "Site_NPC_7100001", "owners": [7100001]},
        "objective:7100001": {"targets": [27, 28, 29]},
    }
    key, note = actor_candidate(item, objects, {})
    assert key == 7100001 and note["name_key"] == old and note["speech_name_key"] == line
    objects["object:27"]["position"] = "Site_NPC_7100002"
    assert not actor_candidate(item, objects, {})
    objects["object:27"]["position"] = "Site_NPC_7100001"
    item["dialogue"]["wise"]["city_actor"]["display_name"] = "乙"
    assert not actor_candidate(item, objects, {})
    item["dialogue"]["wise"]["city_actor"]["display_name"] = "甲"
    del objects["objective:7100001"]
    assert not actor_candidate(item, objects, {})


def test_sibling_roles_match_both_exclusive_targets_without_treating_generic_names_as_avatars():
    profiles = {
        "M": {"id": 2021, "key": "Avatar_Female_Size02_Belle", "name": "铃"},
        "F": {"id": 2011, "key": "Avatar_Male_Size01_Wise", "name": "哲"},
    }
    check_profiles(profiles)
    index = SimpleNamespace(
        steps={51: {"parent": 10, "city_targets": [21, 22]}},
        legacy={f"object:{tag}": {"position": "Office_01", "owners": [51]} for tag in (21, 22)},
    )
    item = _chat([], [], "Chapter03")
    for side, tag in (("M", 21), ("F", 22)):
        profile = profiles[side]
        group = _actor_group(tag=tag, speaker=profile["id"], name=profile["key"])
        key = f"line{side}"
        actor = opening_actor(group)
        actor["source_key"] = key
        item["dialogue"][item["assets"][side]] = {
            "sections": [[{"say": []}, {"say": []}, {"say": [key]}]],
            "city_marks": city_marks([group]),
            "city_actor": actor,
        }
    step, mark = sibling_candidate(item, index, profiles)
    assert step == 51 and mark["value"] == {"M": 21, "F": 22}
    assert mark["action"] == "sibling" and mark["position"] == "Office_01"
    assert not sibling_candidate(item, index, {})
    assert not sibling_candidate(item, index, {"M": profiles["F"], "F": profiles["M"]})
    for changed in ({"owners": [51, 52]}, {"position": "Office_02"}):
        other = deepcopy(index)
        other.legacy["object:21"].update(changed)
        assert not sibling_candidate(item, other, profiles)
    for targets in ([21, 23], [21, 22, 23], [21, 21]):
        other = deepcopy(index)
        other.steps[51]["city_targets"] = targets
        assert not sibling_candidate(item, other, profiles)
    for field, value in (("speaker", 2021), ("name_key", "Chat_Chapter01_name")):
        other = deepcopy(item)
        other["dialogue"]["belle"]["city_actor"][field] = value
        assert not sibling_candidate(other, index, profiles)
    with pytest.raises(ValueError, match="双视角"):
        check_profiles({"M": profiles["M"], "F": profiles["M"]})


def test_implicit_actor_requires_unique_original_key_and_complete_target_group(monkeypatch):
    name = "Main_Chat_Chapter040_140_Name_01"
    second = "Main_Chat_Chapter040_141_Name_01"
    legacy = {
        "object:27": {"position": "A", "owners": [17], "name_key": name},
        "object:28": {"position": "B", "owners": [17], "name_key": second},
        "objective:17": {"targets": [27, 28], "count": 2},
    }
    first = _opening_chat(0, name)
    other = _opening_chat(0, second)
    other["id"] = "perform:141"
    index = SimpleNamespace(
        steps={17: {"subquests": [], "legacy": [{"mission": 5}]}}, legacy=legacy, media={first["id"]: first}
    )
    monkeypatch.setattr("zzz_story.playback.legacy_city.chapter_plan", lambda *_: Chapter([[17]], [], []))
    assert not location_links(index)
    index.media[other["id"]] = other
    assert [v["actions"][0]["value"] for v in location_links(index)[17]] == [27, 28]
    legacy["object:28"]["name_key"] = name
    with pytest.raises(ValueError, match="不唯一"):
        location_links(index)
