"""A city look identifies the local target, not the script that started the conversation."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.playback.city_focus import focused_cast, unique_looks
from zzz_story.sources.city_npcs import bind_npcs, check_npcs


def _line(key, name, actor, title, section=0, node=1, route=None):
    occ = dict(
        asset="chat",
        section=section,
        node=node,
        actor_id=actor,
        avatar=title,
        node_type="MainCityChatPlayStoryNode",
        text_field="dialogueKey",
        hide_name=False,
        is_option=False,
        is_narration=False,
    )
    return dict(
        speaker=name,
        speaker_status="resolved",
        speaker_source="perform",
        source_key=key,
        selected_variant=route,
        perform={"occurrences": [occ]},
    )


def _single():
    proof = {
        "city_marks": [[0, 0, "look", 31]],
        "sections": [
            [{"say": []}, {"say": ["hello"]}, {"options": [["wait", [1, 0]], ["go", [2, 0]]]}],
            [{"set": {"EnterHollowQuest": 0}}, {"jump": [2, 1]}],
            [{"set": {"EnterHollowQuest": 1}}, {"say": []}],
        ],
    }
    item = dict(
        id="perform:91",
        scenes=[dict(chapter="Chapter070")],
        lines=["L"],
        assets={"M": "chat", "F": "chat"},
        dialogue={"chat": proof},
    )
    term = dict(id=81, kind=3014, arguments="ID:42|State:3", quest=42, state=3)
    step = dict(
        parent=2,
        city_targets=[31],
        completion=dict(expression="81", logic="single", terms=[term]),
        legacy=[dict(mission=42, condition=81)],
    )
    npc = dict(npc=77, key="NPCName_77", name="薇薇安", avatar=8, avatar_key="Avatar_Vivian")
    obj = dict(position="Main_Chapter070_Workshop_NPCPos_31", owners=[7], npc=npc)
    tables = {
        k: dict(block="block", cab="cab", sha256="0" * 64) for k in ("NPCSub", "AvatarBase", "MainCityObject")
    }
    meta = dict(legacy=dict(locations=dict(npc_profiles=1)), data=dict(tables=tables))
    index = SimpleNamespace(steps={7: step}, legacy={"object:31": obj}, diagnostics=meta)
    return index, item, {"L": _line("hello", "薇薇安", 8, "Avatar_Vivian")}


def _match(index, item, rows, profiles=None):
    return focused_cast(index, item, check_npcs(index), unique_looks([item]), profiles, rows)


def test_departure_requires_the_exact_outgoing_arms_and_quest_condition():
    index, item, rows = _single()
    before = deepcopy(item)
    k, mark = _match(index, item, rows)
    assert k == 7 and mark["action"] == "focused_npc" and mark["value"] == 31
    assert mark["departure"] == dict(
        mission=42,
        condition=81,
        at=[0, 2],
        variable="EnterHollowQuest",
        options=[dict(key="wait", at=[1, 0], value=0), dict(key="go", at=[2, 0], value=1)],
    )
    assert item == before and "city_events" not in index.steps[7]
    assert not unique_looks([item, deepcopy(item)])


@pytest.mark.parametrize(
    "change", ["jump", "name", "value", "extra", "shared", "missing", "other", "state", "gender"]
)
def test_writes_do_not_start_a_mission_or_make_the_entire_dialogue_conditional(change):
    index, item, rows = _single()
    sections = item["dialogue"]["chat"]["sections"]
    step = index.steps[7]
    if change == "jump":
        sections[1][1] = {"jump": [2, 0]}
    elif change == "name":
        sections[2][0] = {"set": {"Other": 1}}
    elif change == "value":
        sections[2][0] = {"set": {"EnterHollowQuest": 0}}
    elif change == "extra":
        sections[2].append({"set": {"EnterHollowQuest": 0}})
    elif change == "shared":
        step["legacy"][0]["other_steps"] = [43]
    elif change == "missing":
        step["legacy"] = []
    elif change == "other":
        step["legacy"][0]["mission"] = 43
    elif change == "state":
        step["completion"]["terms"][0]["state"] = 2
    else:
        sections[1][1] = {"gender": {"M": [2, 0], "F": [2, 1]}}
    _, mark = _match(index, item, rows)
    assert "departure" not in mark and not mark["conditional"]


@pytest.mark.parametrize(
    "change",
    [
        "route",
        "different",
        "moved",
        "chapter",
        "place",
        "reused",
        "other",
        "order",
        "speaker",
        "actor",
        "target",
        "name",
        "variant",
        "hidden",
        "ambiguous",
    ],
)
def test_a_visible_name_or_a_look_by_itself_cannot_identify_the_chat(change):
    index, item, rows = _single()
    p = item["dialogue"]["chat"]
    line = rows["L"]
    occ = line["perform"]["occurrences"][0]
    if change == "route":
        item["assets"]["F"] = "another"
    elif change == "different":
        p["city_marks"][0][3] = 32
    elif change == "moved":
        p["city_marks"][0][1] = 2
    elif change == "chapter":
        item["scenes"][0]["chapter"] = "Chapter060"
    elif change == "place":
        p["city_marks"].append([0, 0, "position", "Main_Chapter070_Port_PlayerPos_1"])
    elif change == "reused":
        index.steps[7]["city_targets"].append(32)
    elif change == "other":
        p["city_marks"].append([0, 0, "show", 32])
    elif change == "order":
        p["sections"][0].insert(0, {"say": ["other"]})
    elif change == "speaker":
        line["speaker"] = "雨果"
    elif change == "actor":
        occ["actor_id"] = 0
    elif change == "target":
        index.steps[7]["city_targets"] = [32]
    elif change == "name":
        occ["avatar"] = "Avatar_Other"
    elif change == "variant":
        line["selected_variant"] = "M"
    elif change == "hidden":
        occ["hide_name"] = True
    else:
        line["perform"]["occurrences"].append(deepcopy(occ))
    assert _match(index, item, rows) is None


def test_zero_actor_needs_an_independent_object_name_and_local_dialogue_slot():
    index, item, rows = _single()
    npc = index.legacy["object:31"]["npc"]
    del npc["avatar"], npc["avatar_key"]
    npc.update(name="伯顿", override="NPCName_31")
    key = "Main_Chat_Chapter070_91_Name_01"
    rows["L"] = _line("hello", "伯顿", 0, key, node=3)
    proof = item["dialogue"]["chat"]
    proof["sections"][0][:0] = [{"say": []}, {"say": []}]
    proof["city_marks"][0][1] = 2
    assert _match(index, item, rows) is None
    proof["city_actor"] = dict(object=0, slot=0, look=1, speech=3, speaker=0, name_key=key, source_key="hello")
    assert _match(index, item, rows)[1]["role"]["name"] == "伯顿"
    proof["city_actor"]["name_key"] = "Main_Chat_Chapter070_92_Name_01"
    assert _match(index, item, rows) is None


def test_family_follows_the_gender_port_even_when_the_objects_are_declared_in_reverse():
    index, item, rows = _single()
    index.steps[7]["city_targets"] = [32, 31]
    item["lines"] = ["M", "F"]
    proof = item["dialogue"]["chat"]
    proof["sections"] = [
        [{"say": []}, {"say": []}, {"gender": {"M": [2, 0], "F": [1, 0]}}],
        [{"say": []}, {"say": ["F"]}],
        [{"say": []}, {"say": ["M"]}],
    ]
    proof["city_marks"] = [[0, 0, "look", 31], [0, 1, "look", 32]]
    profiles = {}
    for side, section, tag, name in (("M", 2, 32, "铃"), ("F", 1, 31, "哲")):
        title = "Avatar_" + side
        profiles[side] = dict(id=section, key=title, name=name)
        rows[side] = _line(side, name, section, title, section=section, route=side)
        index.legacy[f"object:{tag}"] = dict(
            owners=[7],
            position=f"Main_Chapter070_Workshop_NPCPos_{tag}",
            npc=dict(npc=tag + 100, key=f"NPCName_{tag + 100}", name=name, avatar=section, avatar_key=title),
        )
    index.diagnostics["legacy"]["locations"]["npc_profiles"] = 2
    _, mark = _match(index, item, rows, profiles)
    assert mark["action"] == "focused_family" and mark["value"] == {"F": 31, "M": 32}
    assert mark["nodes"]["M"] == [[0, 1], [0, 2], [2, 1]]
    proof["sections"][0][2]["gender"]["M"] = [1, 0]
    assert _match(index, item, rows, profiles) is None
    proof["sections"][0][2]["gender"] = {"M": [1, 0], "F": [2, 0]}
    assert _match(index, item, rows, profiles) is None


@pytest.mark.parametrize("change", ["source", "owner", "position", "conflict", "avatar", "key", "count"])
def test_corrupt_object_provenance_is_rejected(change):
    index, _, _ = _single()
    obj = index.legacy["object:31"]
    if change == "source":
        index.diagnostics["data"]["tables"].pop("NPCSub")
    elif change == "owner":
        obj["owners"].append(12)
    elif change == "position":
        obj["position"] = "Main_Chapter070_Workshop_NPCPos_32"
    elif change == "conflict":
        obj["npc"]["override"] = "NPCName_32"
    elif change == "avatar":
        obj["npc"]["avatar"] = False
    elif change == "key":
        obj["npc"]["key"] = "NPCName_78"
    else:
        index.diagnostics["legacy"]["locations"]["npc_profiles"] = 0
    with pytest.raises(ValueError, match="NPC"):
        check_npcs(index)


def test_optional_npc_table_cannot_break_an_existing_projection():
    index, _, _ = _single()
    del index.legacy["object:31"]["npc"]
    index.diagnostics["legacy"]["locations"].clear()
    before = deepcopy(index)
    bind_npcs(index, SimpleNamespace(tables={}), {})
    assert index == before and not check_npcs(index)
