"""OVA scene associations and dialogue recovery must remain local to one performance."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.odin import Entry, Node
from zzz_story.playback.ambient import bubble_reading
from zzz_story.playback.dialogue import script_reading
from zzz_story.playback.dialogue_graph import control_graph
from zzz_story.playback.preview import View
from zzz_story.playback.special_catalog import (
    _check_scope,
    _project,
    check_special,
    folder_for,
    tape_folders,
)
from zzz_story.playback.special_comparisons import _departure
from zzz_story.playback.special_contacts import _contacts, _owners, _staging
from zzz_story.playback.special_routes import (
    extend_special,
    project_special,
    supplements,
    verify_supplements,
)
from zzz_story.playback.targets import LineIndex
from zzz_story.playback.voice import voice_routes
from zzz_story.sources.dialogue_nodes import _instruction

FOLDER = "Special1City&Stage"
BASE = "Data/ScriptConfig/Perform/Data/"
STEM = f"Companion_Chat_{FOLDER}_30"
CHAT = BASE + f"Chat/{FOLDER}/{STEM}.asset"
GAL = BASE + f"GalGame/{FOLDER}/GalGame_{FOLDER}_080.asset"


def _proof(**content):
    return {"block": 4, "object": -6, "cab": "cab", "sha256": "a" * 64, **content}


def _episode(tid, token):
    tape = {"id": tid, "name_key": "City_ova", "name": "现场", "resource_groups": [4]}
    return {"tape_id": tid, "tape": tape, "entries": [{"media": token}]}


def _item():
    return {
        "id": "perform:30",
        "registry_only": True,
        "special_tape": 9,
        "kind": "Chat",
        "assets": {"M": CHAT, "F": CHAT},
        "scenes": [],
        "lines": ["line"],
    }


def _row(name=STEM + "_Name01"):
    key = STEM + "_01"
    occ = dict(
        section=0,
        node=0,
        node_type="MainCityChatPlayStoryNode",
        text_field="dialogueKey",
        is_option=False,
        is_narration=False,
        hide_name=False,
        avatar=name,
        actor_id=0,
        start_time=None,
        end_time=None,
        asset=CHAT,
    )
    return {
        "line_id": "line",
        "domain": "companion",
        "chapter": "companion." + FOLDER,
        "source_key": key,
        "text": "哪位？",
        "perform": {"occurrences": [occ], "assets": [CHAT]},
    }


def _table():
    return SimpleNamespace(
        episodes={1: _episode(9, "perform:8")},
        media={
            "perform:8": {"kind": "GalGame", "assets": {"M": GAL, "F": GAL}},
        },
        steps={88: {"parent": 7, "resource_groups": [4], "city_targets": [23]}},
        diagnostics={},
    )


def test_ova_identity_requires_unambiguous_replay_and_both_configured_paths():
    index = _table()
    assert tape_folders(index)[FOLDER]["id"] == 9
    item = _item()
    assert folder_for(item) == FOLDER
    item["assets"]["F"] = CHAT.replace(".asset", "F.asset")
    assert folder_for(item) == FOLDER
    item["assets"]["F"] = CHAT.replace("30", "32")
    assert folder_for(item) is None
    index.episodes[2] = _episode(10, "perform:8")
    assert not tape_folders(index)
    del index.episodes[2]
    index.media["perform:8"]["assets"]["M"] = GAL.replace(FOLDER, "Special4Missing")
    assert not tape_folders(index)


def test_recover_shared_option_without_mutating_published_route_or_crossing_scripts():
    item, row = _item(), _row()
    female = CHAT.replace(".asset", "F.asset")
    item["assets"]["F"] = female
    row["selected_variant"] = "M"
    row["_focus"] = True
    occ = row["perform"]["occurrences"][0]
    occ.update(is_option=True, avatar=None, text_field="textKey", node_type="MainCityChatTransitionDisplayItem")
    original = deepcopy(row)
    key = row["source_key"]
    scripts = {p: _proof(sections=[[{"options": [[key, [-1, -1]]]}]]) for p in (CHAT, female)}
    graphs = {female: {key: [{**occ, "asset": female}]}}
    source = {key: [row]}
    added = supplements(item, scripts, graphs, source, {})
    new = extend_special({**item, "dialogue": scripts}, added)
    assert verify_supplements(new, deepcopy(item), source, {}) == {"line": row}
    assert not voice_routes(new, {"line": row})
    for side in ("M", "F"):
        assert script_reading(new, {"line": row}, side)[0]["_focus"]
    assert row == original and project_special(new, {"line": row})["line"]["selected_variant"] is None
    assert not supplements(item, scripts, graphs, {key: [row, deepcopy(row)]}, {})
    changed = deepcopy(new)
    changed["special_bindings"][0]["occurrences"][0]["node"] = 15
    with pytest.raises(ValueError):
        verify_supplements(changed, deepcopy(item), source, {})
    changed = deepcopy(new)
    changed["special_bindings"].append(deepcopy(added[0]))
    with pytest.raises(ValueError):
        verify_supplements(changed, deepcopy(item), source, {})


def test_hidden_protagonist_occurrence_needs_exact_opposite_avatar_and_never_names_narration():
    item, row = _item(), _row("Brother")
    female = CHAT.replace(".asset", "F.asset")
    item["assets"]["F"] = female
    occ = row["perform"]["occurrences"][0]
    occ.update(hide_name=True)
    row.update(speaker="哥哥", selected_variant="M")
    key = row["source_key"]
    family = {"F": {"key": "Brother", "id": 1, "name": "哥哥"}, "M": {"key": "Sister", "id": 2, "name": "妹妹"}}
    scripts = {p: _proof(sections=[[{"say": [key]}]]) for p in (CHAT, female)}
    event = {**occ, "asset": female, "avatar": "Sister"}
    graphs = {female: {key: [event]}}
    source = {key: [row]}
    added = supplements(item, scripts, graphs, source, family)
    original = deepcopy(row)
    new = extend_special({**item, "dialogue": scripts}, added)
    merged = project_special(new, {"line": row})["line"]
    assert not merged["speaker"] and not merged["selected_variant"] and row == original
    for other in ({}, {"F": family["F"]}, {"F": family["M"], "M": family["F"]}):
        with pytest.raises(ValueError, match="conflicting_special_route"):
            supplements(item, scripts, graphs, source, other)
    event["actor_id"] = 7
    with pytest.raises(ValueError, match="invalid_special_occurrence"):
        supplements(item, scripts, graphs, source, family)


def test_borrowed_option_checks_the_supplemental_address_as_well_as_the_original():
    item = _item()
    scene = {"chapter": "Chapter03", "family": "MainChat", "scene": "0047"}
    item.update(scenes=[scene], lines=["line", "shared"])
    item["assets"]["F"] = CHAT[:-6] + "F.asset"
    stem = BASE + "Chat/Chapter03/MainChat_Chapter03_0047"
    paths = [stem + ".asset", stem + "F.asset"]
    event = dict(
        node_type="MainCityChatTransitionDisplayItem",
        text_field="textKey",
        is_option=True,
        is_narration=False,
        hide_name=False,
    )
    borrowed = dict(
        **scene,
        source_key="MainChat_Chapter03_0047_02",
        perform={"occurrences": [{**event, "asset": p} for p in paths]},
    )
    rows = {"line": _row(), "shared": borrowed}
    with pytest.raises(ValueError, match="invalid_special_origin"):
        _check_scope(item, FOLDER, rows)
    item["special_bindings"] = [dict(line="shared", side="F", occurrences=[event])]
    assert _check_scope(item, FOLDER, rows) == ["shared"]
    event.update(
        node_type="MainCityChatBlackScreenNode", text_field="dialogueKeys", is_option=False, is_narration=True
    )
    with pytest.raises(ValueError, match="invalid_special_origin"):
        _check_scope(item, FOLDER, rows)


def test_departure_follows_the_positive_write_and_requires_a_terminal_exit():
    proof = _proof(
        sections=[
            [{"options": [["wait", [2, 0]], ["go", [1, 0]]]}],
            [{"set": {"TalkChoosen1": 1}}, {"say": []}],
            [{"set": {"TalkChoosen1": 0}}],
        ]
    )
    assert _departure(proof, [1, 1]) == ("go", "wait")
    assert not _departure(proof, [2, 0])
    proof["sections"][2][0]["set"]["TalkChoosen1"] = 1
    assert not _departure(proof, [1, 1])
    proof["sections"][2][0]["set"]["TalkChoosen1"] = 0
    proof["sections"][1].append({"say": ["later"]})
    assert not _departure(proof, [1, 1])


def test_tail_ends_at_first_absent_play_story_and_keeps_full_proof():
    item, row = _item(), _row()
    rows = {"line": row}
    next_key = STEM + "_02"
    sections = [[{"say": [row["source_key"]]}, {"say": [next_key]}]]
    event = {**row["perform"]["occurrences"][0], "node": 1}
    scripts = {CHAT: _proof(sections=sections, occurrences={next_key: [event]})}
    index = _table()
    lines = LineIndex.build([], [], [row])
    result = _project(deepcopy(item), scripts, rows, lines.sources, {}, {})
    assert result["special_missing_tail"] == {"node": 1, "keys": [next_key]}
    assert result["dialogue"][CHAT]["sections"] == sections
    check_special(index, result, item, lines, rows, tape_folders(index))
    index.media[item["id"]] = result
    view = View(index, {}, "M", False, True, rows)
    text = "".join(view.dialogue(item["id"]))
    assert text.index("哪位？") < text.index("1 句缺少原文")
    result["special_missing_tail"]["node"] = 0
    with pytest.raises(ValueError, match="缺文"):
        check_special(index, result, item, lines, rows, tape_folders(index))
    with pytest.raises(ValueError, match="ambiguous_special_tail"):
        _project(deepcopy(item), scripts, rows, lines.sources, {}, {next_key: "存在"})
    sections[0].append({"say": [row["source_key"]]})
    with pytest.raises(ValueError):
        _project(deepcopy(item), scripts, rows, lines.sources, {}, {})


@pytest.mark.parametrize("reason", ["position", "name", "shared", "group", "wrong_tape", "hidden", "wrong_node"])
def test_contact_requires_one_owner_scoped_name_spoken_on_both_routes(reason):
    index = _table()
    row, item = _row(), _item()
    rows = {"line": row}
    item["dialogue"] = {CHAT: _proof(sections=[[{"say": [row["source_key"]]}]])}
    obj = {"tag": 23, "position": "Plaza_NPCPos_Special1_88_2", "name_key": STEM + "_Name01", "name": "影院员工"}
    item["special_contact"] = {"step": 88, "objects": [obj]}
    folders = tape_folders(index)

    def link():
        return _contacts(item, rows, _owners(index), folders, index)

    assert link()[1]["actions"][0]["action"] == "special_actor"
    if reason == "position":
        obj["position"] = "Plaza_NPCPos_Special1_89_2"
    elif reason == "name":
        obj["name_key"] = STEM + "_Name02"
    elif reason == "shared":
        index.steps[99] = {"city_targets": [23]}
    elif reason == "group":
        index.steps[88]["resource_groups"] = [2]
    elif reason == "wrong_tape":
        item["special_tape"] = 10
    elif reason == "hidden":
        row["perform"]["occurrences"][0]["hide_name"] = True
    else:
        row["perform"]["occurrences"][0]["node"] = 1
    with pytest.raises(ValueError):
        link()


def test_staging_requires_unconditional_target_and_same_views():
    item = _item()
    parts = [[{"say": []}, {"options": [["A", [1, 0]], ["B", [2, 0]]]}], [{"say": []}], [{"say": []}]]
    proof = _proof(sections=parts, special_marks=[[0, 0, "look", 23]])
    item["dialogue"] = {CHAT: proof}
    objects = {23: {"position": "Plaza_NPCPos_Special1_88_2"}}
    assert _staging(item, objects) == {("look", 23): {"F": [[0, 0]], "M": [[0, 0]]}}
    proof["special_marks"] = [[1, 0, "look", 23]]
    with pytest.raises(ValueError):
        _staging(item, objects)
    proof["special_marks"] = [[0, 0, "position", "Plaza_PlayerPos_Special1_88_2"]]
    assert ("position", 23) in _staging(item, objects)
    item["assets"]["M"] = "other"
    item["dialogue"]["other"] = _proof(sections=parts)
    with pytest.raises(ValueError):
        _staging(item, objects)


def test_parallel_bubbles_require_different_verified_slots_even_for_nested_overlaps():
    item = {**_item(), "kind": "Bubble", "lines": ["a", "b", "c"]}
    cues = [["a", 0, 9], ["b", 0, 3], ["c", 4, 8]]
    item["bubble"] = {CHAT: _proof(cues=cues)}
    rows = {}
    for n, (key, start, end) in enumerate(cues, 1):
        occ = dict(
            asset=CHAT,
            section=0,
            node=n,
            node_type="GalBubbleStoryNode",
            text_field="Text",
            is_option=False,
            speaker_slot=key,
            start_time=start,
            end_time=end,
        )
        rows[key] = {"line_id": key, "source_key": key, "text": key, "perform": {"occurrences": [occ]}}
    assert all(r["_bubble"]["parallel"] for r in bubble_reading(item, rows, "F"))
    for bad in ("a", None, ""):
        rows["c"]["perform"]["occurrences"][0]["speaker_slot"] = bad
        with pytest.raises(ValueError, match="overlapping"):
            bubble_reading(item, rows, "F")
    rows["c"]["perform"]["occurrences"][0]["speaker_slot"] = "c"
    del item["special_tape"]
    with pytest.raises(ValueError, match="overlapping"):
        bubble_reading(item, rows, "F")


def test_negative_cancel_stops_without_making_other_negative_targets_legal():
    sections = [[{"say": ["开始"]}, {"confirm": [[1, 0], [-1, -1]]}], [{"say": ["确定"]}]]
    nodes, links = control_graph(sections, "M")
    yes, no = links[0, 1]
    assert nodes[yes] == {"say": ["确定"]} and nodes[no] == {"boundary": "取消后续未绑定"}
    sections[0][1]["confirm"] = [[-1, -1], [1, 0]]
    with pytest.raises(ValueError, match="unknown_target"):
        control_graph(sections, "M")


def test_zero_placeholder_requires_disabled_transition_and_absent_text():
    def node(kind, **args):
        return Node("Logic." + kind + ", Logic", None, [Entry(k, v) for k, v in args.items()])

    def keys(enabled, text):
        cfg = node("TransitionWithActionsCfg", IsTransition=enabled, DialogueKey="0")
        action = node("MainCityChatTransitionWithActionsNode", Cfg=cfg)
        return _instruction(action, (0, 0), True, text=text)["say"]

    assert keys(False, {}) == []
    assert keys(0, {}) == keys(True, {}) == keys(False, {"0": "有原文"}) == ["0"]
