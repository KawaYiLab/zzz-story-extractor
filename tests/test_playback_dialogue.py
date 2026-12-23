import copy
from types import SimpleNamespace

import pytest

from zzz_story.odin import Entry, Node, OdinError
from zzz_story.playback.city_effects import actions_for, reading_decision
from zzz_story.playback.city_tracking import tracking_sources, tracking_target
from zzz_story.playback.dialogue import (
    _with_optional_loading,
    connect_dialogues,
    dialogue_counts,
    script_reading,
    validate_dialogue,
)
from zzz_story.playback.flow import trace_graph
from zzz_story.playback.line_context import resolve_line
from zzz_story.playback.loading import (
    attach_sources,
    check_loading,
    loading_counts,
    loading_rows,
)
from zzz_story.playback.outcomes import (
    choice_text,
    choices_for_exit,
    choices_for_nodes,
    continuation_notes,
    outcome_counts,
    path_tests,
)
from zzz_story.playback.plan import Event
from zzz_story.playback.presentation import Passage, path_text
from zzz_story.playback.preview import View, line_text
from zzz_story.playback.result_pins import check_binding
from zzz_story.playback.review import dialogue_review
from zzz_story.playback.script import Action, Graph, Pin
from zzz_story.playback.voice import reading, voice_routes
from zzz_story.sources import dialogue_nodes
from zzz_story.sources.gameplay import Suite
from zzz_story.sources.playback_resources import MhyError, Resources
from zzz_story.sources.transition_text import requests


def _proof(sections):
    return {"sections": sections, "block": 4, "cab": "cab", "object": -7, "sha256": "f" * 64}


def _case(sections, female=None):
    scripts = {"a.asset": _proof(sections)}
    if female:
        scripts["b.asset"] = _proof(female)
    item = {
        "id": "perform:7",
        "kind": "GalGame",
        "title": "测试",
        "assets": {"M": "a.asset", "F": "b.asset" if female else "a.asset"},
        "dialogue": scripts,
    }
    rows = {}
    for path, script in scripts.items():
        for s, section in enumerate(script["sections"]):
            for n, instr in enumerate(section):
                labels = [v[0] for v in instr.get("options", ())]
                for key in instr.get("say", labels):
                    row = rows.setdefault(
                        key,
                        {
                            "line_id": key,
                            "source_key": key,
                            "text": key,
                            "speaker": "甲",
                            "chapter": "Chapter00",
                            "family": "GalGame",
                            "scene": "1",
                            "line_type": "option" if labels else "dialogue",
                            "perform": {"assets": [], "occurrences": []},
                        },
                    )
                    record = row["perform"]
                    if path not in record["assets"]:
                        record["assets"].append(path)
                    record["occurrences"].append(
                        {
                            "section": s,
                            "node": n,
                            "asset": path,
                            "is_option": bool(labels),
                        }
                    )
    item["lines"] = sorted(rows)
    return item, rows


def _index(item):
    return SimpleNamespace(media={item["id"]: item}, diagnostics={})


def _render(item, rows, side):
    return "\n".join(View(_index(item), {}, side, False, False, rows).dialogue(item["id"]))


def _chat_roles():
    script = [
        [{"say": ["start"]}, {"options": [["left", [1, 0]], ["right", [1, 0]]]}],
        [{"say": ["end"]}, {"say": ["last"]}],
    ]
    item, rows = _case(script, [[{"say": ["opposite"]}]])
    item["kind"] = "Chat"
    for key, row in rows.items():
        row.update(
            speaker_status="resolved", speaker_source="perform", speaker="铃" if key == "opposite" else "哲"
        )
        row["perform"]["occurrences"][0].update(
            node_type="MainCityChatPlayStoryNode",
            text_field="dialogueKey",
            actor_id=0,
            avatar="Name_01",
            hide_name=False,
            is_narration=False,
        )
    rows["start"].update(speaker=None, line_type="option", speaker_status="unknown", speaker_source="none")
    rows["left"]["line_type"] = "dialogue"
    return item, rows


def test_speech_node_and_choice_override_catalog_only_in_the_selected_reading():
    item, rows = _chat_roles()
    original = copy.deepcopy(rows)
    seq = script_reading(item, rows, "M")
    assert [r["_choice"] for r in seq] == [None, 1, 2, None, None]
    assert seq[0]["_catalog_role"] == "option" and seq[0]["line_type"] == "dialogue"
    assert seq[0]["_speaker_witness"] == "end" and seq[0]["speaker"] == "哲"
    assert seq[1]["_catalog_role"] == "dialogue" and seq[1]["line_type"] == "option"
    body = "\n".join(line_text(seq))
    assert "**哲**　start" in body and body.count("**选项 ") == 2 and "署名依据" not in body
    assert "署名依据" in "\n".join(line_text(seq, detail=True))
    assert rows == original
    assert script_reading(item, rows, "F")[0]["speaker"] == "铃"


@pytest.mark.parametrize(
    "failure",
    ["actor", "avatar", "hidden", "narration", "kind", "field", "conflict", "source", "unresolved", "other_path"],
)
def test_speech_requires_an_unambiguous_visible_witness_on_this_route(failure):
    item, rows = _chat_roles()
    occurrence = rows["start"]["perform"]["occurrences"][0]
    if failure == "conflict":
        rows["last"]["speaker"] = "另一个人"
    elif failure in ("source", "unresolved", "other_path"):
        for key in ("end", "last"):
            if failure == "other_path":
                rows[key]["perform"]["occurrences"][0]["avatar"] = "Name_02"
            else:
                rows[key]["speaker_source" if failure == "source" else "speaker_status"] = "unknown"
    else:
        occurrence.update(
            {
                "actor": {"actor_id": 1},
                "avatar": {"avatar": ""},
                "hidden": {"hide_name": True},
                "narration": {"is_narration": True},
                "kind": {"node_type": "Other"},
                "field": {"text_field": "titleKey"},
            }[failure]
        )
    seq = script_reading(item, rows, "M")
    assert not seq[0]["speaker"] and "_speaker_witness" not in seq[0]
    assert "**选项**" not in "\n".join(line_text(seq))


def test_only_enabled_transition_actions_and_positive_exit_requests():
    def node(name, **args):
        return Node("Logic." + name + ", Logic", None, [Entry(k, v) for k, v in args.items()])

    def action(active, key):
        cfg = node("TransitionWithActionsCfg", IsTransition=active, TransitionID=7, DialogueKey=key)
        return node("MainCityChatTransitionWithActionsNode", Cfg=cfg)

    exit_node = "MainCityChatSetExitChatTransitionNode"
    parts = [
        [action(False, ""), action(1, ""), action(True, 7), action(True, "7")],
        [node(exit_node, TransitionID=True), node(exit_node, TransitionID=5)],
    ]
    assert requests(parts) == [(0, 3, 7, "7"), (1, 1, 5, None)]


def test_transition_follows_just_one_ui_outcome_and_has_no_spurious_dialogue_row():
    item, rows = _case(
        [
            [{"options": [["帮帮他", [1, 0]], ["一会再说", [3, 0]]]}],
            [{"ui": [[2, 0], [3, 0]]}],
            [{"say": ["71"]}, {"set": {"done": 1}}],
            [{"set": {"done": 0}}],
        ]
    )
    del rows["71"]
    item.update(kind="Chat", scenes=[{"chapter": "A"}], lines=list(rows))
    tip = dict(at=[2, 0], transition=71, tip=3, source_key="K", text="好啦，{F#铃}{M#哲}！", original="71")
    item["dialogue"]["a.asset"]["loading"] = [tip]
    validate_dialogue(item, rows)
    body = _render(item, rows, "F")
    assert body.index("帮帮他") < body.index("界面分支 1") < body.index("好啦，铃！") < body.index("一会再说")
    assert "> > *转场提示*" in body and "71" not in body and "界面分支 2" not in body
    assert "好啦，哲！" in _render(item, rows, "M")
    assert [r["line_id"] for r in reading(item, rows, "M")] == ["帮帮他", "一会再说"]
    for changed in (dict(transition=7), dict(at=[-1, 0]), dict(at=[0, 0]), dict(tip=True), dict(text=" ")):
        item["dialogue"]["a.asset"]["loading"] = [{**tip, **changed}]
        with pytest.raises(ValueError, match="invalid_transition"):
            validate_dialogue(item, rows)


def test_exit_note_is_conditioned_on_confirmation_and_source_identity_across_routes():
    item, rows = _case(
        [
            [{"say": ["出发吗"]}, {"confirm": [[1, 0], [2, 0]]}],
            [{"say": []}, {"set": {"go": 1}}],
            [{"say": ["再等等"]}],
            [{"say": []}],
        ]
    )
    item.update(kind="Chat", scenes=[{"chapter": "A"}])
    tip = dict(at=[1, 0], transition=7, tip=3, source_key="T", text="{F#铃}{M#哲}出发了", original=None)
    proof = item["dialogue"]["a.asset"]
    proof.update(loading=[tip, {**tip, "at": [3, 0]}], city_marks=[[1, 0, "exit", 7], [3, 0, "exit", 7]])
    story = [
        dict(
            line_id=k,
            source_key=s,
            text=name + "出发了",
            selected_variant=route,
            chapter="A",
            family="Chat",
            scene="1",
        )
        for k, s, name, route in (("a", "T", "铃", "F"), ("b", "T", "哲", "M"), ("c", "X", "铃", "F"))
    ]
    attach_sources(item["dialogue"], story)
    assert tip["lines"] == {"F": "a", "M": "b"}
    index = _index(item)
    index.legacy = {"exists": True}
    src = dict(block="block", cab="cab", sha256="a" * 64)
    index.diagnostics = {
        "dialogue": {
            "loading": {"status": "checked", "sources": {"TransitionConfig": src, "LoadingPageTips": src}}
        }
    }
    check_loading(index, story)
    assert not list(loading_rows(index, {"B"}))
    assert loading_counts(list(loading_rows(index, {"A"}))) == dict(
        media=1, route_nodes=2, source_keys=1, linked_lines=2
    )
    reader = SimpleNamespace(rows=lambda f: list(rows.values()) + story if f == "story.jsonl" else [])
    ctx = resolve_line(reader, index, "a", context=False)
    assert ctx.project(index, "M")[0] == []
    tokens, selected = ctx.project(index, "F")
    assert tokens == [item["id"]]
    body = _render(item, selected, "F")
    assert body.index("确认后") < body.index("**→**　*对话结束时的转场提示*　铃出发了") < body.index("取消后")
    assert body.count("铃出发了") == 1
    assert not resolve_line(reader, index, "c", context=False).tokens
    tip["lines"]["F"] = "c"
    with pytest.raises(ValueError, match="转场提示"):
        check_loading(index, story)


def test_deferred_shared_option_recovery_preserves_exit_on_the_rest_branch():
    item, rows = _case([
        [{"options": [["休息", [1, 0]], ["离开", [2, 0]]]}],
        [{"set": {"TimeGroup": 1}}, {"say": []}],
        [{"set": {"TimeGroup": 0}}],
    ])
    item["kind"] = "Chat"
    proof = item.pop("dialogue")
    tip = dict(at=[1, 1], transition=10162, tip=5, source_key="T", text="挑盘录像带吧。", original=None)
    proof["a.asset"].update(loading=[tip], city_marks=[[1, 1, "exit", 10162]])
    before = copy.deepcopy(proof)
    with pytest.raises(ValueError, match="missing_text"):
        _with_optional_loading({**item, "lines": ["休息"]}, proof, {"休息": rows["休息"]})
    assert proof == before
    result = _with_optional_loading(item, proof, rows)
    assert result["dialogue"] == before
    for side in ("F", "M"):
        body = _render(result, rows, side)
        assert body.count(tip["text"]) == 1
        assert body.index("休息") < body.index(tip["text"]) < body.index("离开")
    proof["a.asset"]["loading"] = [{**tip, "transition": 3}]
    fallback = _with_optional_loading(item, proof, rows)
    assert "loading" not in fallback["dialogue"]["a.asset"]
    assert proof["a.asset"]["loading"][0]["transition"] == 3
    assert fallback["dialogue"]["a.asset"]["city_marks"] == [[1, 1, "exit", 10162]]


def test_dialogue_review_counts_reachable_boundaries_once_across_sides_and_chapter_aliases():
    item, _ = _case(
        [
            [{"say": ["问"]}, {"gender": {"F": [1, 0], "M": [2, 0]}}],
            [{"options": [["回到开头", [3, 0]], ["离开", [-1, 0]]]}],
            [{"say": ["结束"]}],
            [{"say": ["答"]}, {"jump": [1, 0]}],
        ]
    )
    item["scenes"] = [{"chapter": "C"}, {"chapter": "CC"}]
    index = _index(item)
    index.media["other"] = {"scenes": [{"chapter": "D"}], "dialogue_gap": "missing_text"}
    report = dialogue_review(index, {"C", "CC"})
    assert report["counts"] == dict(total=1, projected=1, unresolved=0, open=1, repeats=1, messages=0)
    assert report["boundaries"] == {"perform:7": {"F": ["选项后续未绑定"]}}
    assert dialogue_review(index)["counts"]["unresolved"] == 1


def test_only_untargeted_jumps_may_follow_a_city_choice(monkeypatch):
    def node(kind, **values):
        return Node("Logic.MainCityChat" + kind + ", Logic", None, [Entry(k, v) for k, v in values.items()])

    arm = node("TransitionDisplayItem", textKey="继续", bindSectionIndex=1, bindSubSectionIndex=0)
    choice = node("TransitionNode", transitionList=Node(None, None, [Entry(None, [arm])]))
    jump = node("JumpChapterNode", chapterIndex=0, subIndex=0)
    say = node("PlayStoryNode", dialogueKey="下一句")
    monkeypatch.setattr(dialogue_nodes, "story_sections", lambda _: ("name", [[choice, jump, jump], [say]]))
    sections = dialogue_nodes.dialogue_nodes(b"")
    assert sections[0][1:] == [{"jump": [0, 0]}, {"jump": [0, 0]}]
    item, rows = _case(sections)
    validate_dialogue(item, rows)
    assert [r["text"] for r in reading(item, rows, "F")] == ["继续", "下一句"]
    for tail in ({"jump": [0, 2]}, {"say": []}, {"say": ["错序"]}):
        broken, lines = _case([[sections[0][0], tail, {"jump": [0, 0]}], [sections[1][0]]])
        with pytest.raises(ValueError, match="instruction_after_branch"):
            validate_dialogue(broken, lines)
    sections[0][0]["options"][0][1] = [0, 1]
    with pytest.raises(ValueError, match="instruction_after_branch"):
        validate_dialogue(item, rows)


def test_jump_into_middle_of_sibling_and_single_reunion():
    item, rows = _case(
        [
            [{"options": [["谈正事", [1, 0]], ["被追债", [3, 0]]]}],
            [{"say": ["有委托"]}, {"say": ["共同叙述"]}, {"gender": {"M": [2, 0], "F": [4, 0]}}],
            [{"say": ["男"]}, {"say": ["结束"]}],
            [{"say": ["在躲人"]}, {"jump": [1, 1]}],
            [{"say": ["女"]}, {"jump": [2, 1]}],
        ]
    )
    original = copy.deepcopy(rows)
    validate_dialogue(item, rows)
    for side, spoken in (("M", "男"), ("F", "女")):
        view = reading(item, rows, side)
        assert [r["text"] for r in view] == ["谈正事", "有委托", "被追债", "在躲人", "共同叙述", spoken, "结束"]
        assert [r["_depth"] for r in view] == [0, 1, 0, 1, 0, 0, 0]
        assert [r["_choice"] for r in view][:4] == [1, None, 2, None]
        md = _render(item, rows, side)
        assert "**选项 2**　被追债\n\n> **甲**　在躲人\n\n**甲**　共同叙述" in md
    assert rows == original
    assert reading(item, rows, None) == [rows[key] for key in item["lines"]]
    assert dialogue_counts(_index(item))["dialogue_distinct_targets"] == 1


def test_identical_destinations_and_repeated_occurrences_preserve_actual_plays():
    item, rows = _case(
        [
            [{"say": ["开始"]}, {"options": [["一", [1, 0]], ["二", [1, 0]]]}],
            [{"say": ["接话"]}, {"say": ["开始"]}],
        ]
    )
    validate_dialogue(item, rows)
    result = reading(item, rows, "F")
    assert [r["text"] for r in result] == ["开始", "一", "二", "接话", "开始"]
    assert not any(r["_depth"] for r in result)
    assert dialogue_counts(_index(item))["dialogue_distinct_targets"] == 0


def test_confirm_after_one_option_other_option_leaves_chat_without_dialogue():
    item, rows = _case(
        [
            [{"options": [["走吧", [1, 0]], ["再等等", [3, 0]]]}],
            [{"confirm": [[2, 0], [3, 0]]}],
            [{"say": ["扶起"]}],
            [{"say": []}],
        ]
    )
    validate_dialogue(item, rows)
    md = _render(item, rows, "F")
    assert "**选项 1**　走吧\n\n> *确认后*\n\n> > **甲**　扶起\n\n**选项 2**　再等等" in md
    assert "取消后" not in md


def test_ui_conditions_are_not_character_dialogue_and_have_neutral_labels():
    item, rows = _case(
        [
            [{"ui": [[1, 0], [2, 0]]}],
            [{"say": ["先"]}, {"jump": [3, 0]}],
            [{"say": ["后"]}, {"jump": [3, 0]}],
            [{"say": ["共用"]}],
        ]
    )
    validate_dialogue(item, rows)
    md = _render(item, rows, "M")
    assert "界面分支 1" in md and "界面分支 2" in md and md.count("共用") == 1
    assert "成功" not in md and "失败" not in md


def test_unbound_choice_does_not_wrap_to_last_section():
    item, rows = _case(
        [
            [{"options": [["保留", [-1, 0]], ["继续", [1, 0]]]}],
            [{"say": ["继续后"]}],
        ]
    )
    validate_dialogue(item, rows)
    md = _render(item, rows, "M")
    assert "保留　*后续未绑定*" in md and md.count("继续后") == 1
    assert md.index("继续后") > md.index("选项 2")


@pytest.mark.parametrize(
    ("instruction", "reason"),
    [
        ({"jump": [0, 0]}, "loop"),
        ({"jump": [1, -1]}, "unknown_target"),
        ({"jump": [False, 1]}, "invalid_address"),
        ({"gender": {"M": [0, 0]}}, "unsupported_instruction"),
        ({"options": [["选", [-2, 0]]]}, "unknown_target"),
        ({"custom": []}, "unsupported_instruction"),
    ],
)
def test_unknown_or_looping_branch_never_guesses(instruction, reason):
    item, rows = _case([[{"say": ["开头"]}, instruction]])
    with pytest.raises(ValueError, match=reason):
        validate_dialogue(item, rows)


def test_repeatable_questions_are_shown_once_and_the_exit_rejoins_after_chat():
    item, rows = _case(
        [
            [{"options": [["聊聊", [1, 0]], ["先不聊了", [5, 0]]]}],
            [{"say": ["请问吧"]}, {"options": [["话题甲", [2, 0]], ["话题乙", [3, 0]], ["告辞", [4, 0]]]}],
            [{"say": ["甲的答复"]}, {"jump": [1, 1]}],
            [{"say": ["乙的答复"]}, {"options": [["再问", [1, 1]]]}],
            [{"say": ["下次见"]}, {"say": ["随后出门"]}],
            [{"say": ["有空再说"]}, {"jump": [4, 1]}],
        ]
    )
    original = copy.deepcopy(item)
    validate_dialogue(item, rows)
    for side in ("F", "M"):
        body = _render(item, rows, side)
        assert body.count("返回第 1 组开头") == 2
        assert body.count("可重复提问 · 第 1 组") == 1
        assert body.count("随后出门") == body.count("甲的答复") == body.count("乙的答复") == 1
        assert body.index("甲的答复") < body.index("话题乙") < body.index("告辞")
        assert body.index("下次见") < body.index("先不聊了") < body.index("随后出门")
        assert reading(item, rows, side)[-1]["_depth"] == 0
        assert choices_for_nodes(item["dialogue"]["a.asset"], side, [[4, 0]]) is None
    assert item == original


def test_repeat_from_intro_is_distinct_from_a_loop_without_a_menu_or_exit():
    item, rows = _case(
        [
            [{"say": []}, {"say": ["还有问题吗"]}, {"options": [["请说", [1, 0]], ["不问了", [2, 0]]]}],
            [{"say": ["答复"]}, {"jump": [0, 0]}],
            [{"say": ["再会"]}],
        ]
    )
    body = _render(item, rows, "M")
    assert body.index("可重复提问") < body.index("还有问题吗") < body.index("返回第 1 组开头")
    assert body.count("还有问题吗") == 1
    for graph in (
        [[{"options": [["x", [1, 0]], ["y", [2, 0]]]}], [{"jump": [0, 0]}], [{"jump": [0, 0]}]],
        [
            [{"options": [["x", [1, 0]], ["y", [2, 0]]]}],
            [{"options": [["a", [2, 0]], ["b", [3, 0]]]}],
            [{"jump": [1, 0]}],
            [{"say": ["exit"]}],
        ],
    ):
        with pytest.raises(ValueError, match="loop"):
            validate_dialogue(*_case(graph))


def test_only_known_empty_boundaries_are_marked_and_never_wrap():
    item, rows = _case(
        [
            [{"options": [["a", [1, 0]], ["b", [2, 0]], ["c", [3, 0]]]}],
            [],
            [{"say": ["答复"]}, {"jump": [2, 2]}],
            [{"say": ["查看"]}, {"ui": [[-1, -1]]}],
        ]
    )
    validate_dialogue(item, rows)
    body = _render(item, rows, "M")
    assert "后续指向空段" in body and "后续指向段末" in body and "界面后续未绑定" in body
    assert body.count("答复") == 1
    item["dialogue"]["a.asset"]["sections"][2][-1] = {"jump": [2, 3]}
    with pytest.raises(ValueError, match="unknown_target"):
        validate_dialogue(item, rows)


def test_ui_message_attaches_once_before_continuation_and_sync_is_silent():
    item, rows = _case(
        [
            [{"options": [["睡觉", [1, 0]], ["再等等", [3, 0]]]}],
            [{"say": ["打开手机"]}, {"message": [12, [[2, 0]]]}],
            [{"say": ["睡着"]}, {"sync": 12}],
            [{"say": ["不睡"]}],
        ]
    )
    validate_dialogue(item, rows)
    events = [
        {"sender": "甲", "references": [{"role": "message", "text": "晚上好"}]},
        {
            "sender": None,
            "references": [{"role": "option_1", "text": "你好"}, {"role": "option_2", "text": "晚安"}],
        },
    ]
    view = View(_index(item), {}, "M", False, False, rows, threads={12: events})
    md = "\n".join(view.dialogue(item["id"]))
    assert md.count("晚上好") == 1
    assert (
        md.index("打开手机")
        < md.index("晚上好")
        < md.index("可选回复 2")
        < md.index("查看短信后")
        < md.index("睡着")
        < md.index("再等等")
    )
    assert "打开短信，内容待核实" in _render(item, rows, "F")


def test_quest_tracking_never_implies_an_order_between_targets():
    item, rows = _case(
        [
            [{"say": ["选择任务"]}, {"track": [[912, [1, 0]], [828, [2, 0]]]}],
            [{"say": ["甲的任务"]}],
            [{"say": ["乙的任务"]}],
        ]
    )
    validate_dialogue(item, rows)
    body = _render(item, rows, "M")
    assert "任务追踪分支 1" in body and "任务追踪分支 2" in body
    item["dialogue"]["a.asset"]["sections"][0][1]["track"][1][0] = 912
    with pytest.raises(ValueError, match="invalid_quest_track"):
        validate_dialogue(item, rows)


def test_verified_quest_tracking_survives_silent_arms_and_needs_a_matching_write():
    sections = [
        [{"say": ["选委托"]}, {"track": [[12, [1, 0]], [33, [2, 0]]]}],
        [{"set": {"TrackQuest": 12}}],
        [{"set": {"TrackQuest": 33}}],
    ]
    item, rows = _case(sections, copy.deepcopy(sections))
    item["kind"] = "Chat"
    index = _index(item)
    quests = {12: dict(id=12, name_key="QuestName_12", kind=4, name="甲")}
    body = "\n".join(View(index, quests, "M", False, False, rows).dialogue(item["id"]))
    assert "追踪选项 1 · 《甲》" in body and "追踪选项 2 · 任务名称待核查" in body
    assert tracking_sources(index, 12, "M") == [item["id"]]
    assert next(actions_for(item, "M"))["targets"][0] == {"quest": 12, "write_at": [1, 0], "after": "end"}
    for wrong in ({"TrackQuest": 99}, {"Count": 12}, {"TrackQuest": 12, "Score": 1}):
        sections[1][0] = {"set": wrong}
        assert not tracking_sources(index, 12, "M") and tracking_sources(index, 12, "F")
        assert "targets" not in next(actions_for(item, "M"))
        assert "追踪选项" not in _render(item, rows, "M")
    sections[0].pop()
    sections.append([{"track": [[12, [1, 0]], [33, [2, 0]]]}])
    sections[1][0] = {"set": {"TrackQuest": 12}}
    assert not tracking_sources(index, 12, "M")


def test_tracking_can_name_an_objective_only_with_one_verified_entry():
    index = SimpleNamespace(
        steps={
            7: dict(
                id=7, chain=7, parent=40, parent_name="甲", offset=0, open_start=True, city_path={"previous": []}
            )
        }
    )
    quests = {
        40: dict(id=40, kind=4, name_key="QuestName_40", name="甲"),
        7: dict(id=7, target_key="QuestTarget_7", target="出发", previous=[]),
    }
    assert tracking_target(index, quests, 40) == dict(quest=40, name="甲", first_step=7, objective="出发")
    quests[7]["previous"] = [6]
    assert tracking_target(index, quests, 40) == dict(quest=40, name="甲")
    quests[7]["previous"] = []
    index.steps[8] = {**index.steps[7], "id": 8, "chain": 8}
    assert tracking_target(index, quests, 40) == dict(quest=40, name="甲")
    quests[40]["name_key"] = "QuestName_41"
    assert tracking_target(index, quests, 40) == dict(quest=40)


def test_subset_of_options_can_share_a_response_without_repetition():
    item, rows = _case(
        [
            [{"options": [["a", [1, 0]], ["b", [1, 0]], ["c", [2, 0]]]}],
            [{"say": ["x"]}],
            [{"say": ["y"]}],
        ]
    )
    validate_dialogue(item, rows)
    md = _render(item, rows, "F")
    assert "选项 1、2 的共同后续" in md and md.count("　x") == 1
    assert md.index("选项 3") < md.index("　y") < md.index("共同后续")


def test_partial_merge_then_complete_merge_and_crossing_arms():
    item, rows = _case(
        [
            [{"options": [["a", [1, 0]], ["b", [2, 0]], ["c", [3, 0]]]}],
            [{"say": ["x"]}, {"jump": [5, 0]}],
            [{"say": ["y"]}, {"jump": [4, 0]}],
            [{"say": ["z"]}, {"jump": [4, 0]}],
            [{"say": ["半途汇合"]}, {"jump": [5, 0]}],
            [{"say": ["大团圆"]}],
        ]
    )
    validate_dialogue(item, rows)
    md = _render(item, rows, "M")
    assert "选项 2、3 的共同后续" in md and md.count("半途汇合") == md.count("大团圆") == 1
    assert [r["_depth"] for r in reading(item, rows, "M")][-2:] == [1, 0]
    # An arm of an inner decision overlaps an outside branch without a shared postdominator.
    item, rows = _case(
        [
            [{"options": [["a", [1, 0]], ["b", [2, 0]]]}],
            [{"options": [["inner", [2, 0]], ["other", [3, 0]]]}],
            [{"say": ["x"]}],
            [{"say": ["y"]}],
        ]
    )
    with pytest.raises(ValueError, match="crossing_branches"):
        validate_dialogue(item, rows)


def test_projection_rejects_tampered_occurrences_and_disconnected_text():
    item, rows = _case([[{"say": ["x"]}], [{"say": ["y"]}]])
    with pytest.raises(ValueError, match="unreachable_text"):
        validate_dialogue(item, rows)
    rows["x"]["perform"]["occurrences"][0]["node"] = 1
    with pytest.raises(ValueError, match="missing_text"):
        validate_dialogue(item, rows)
    item["dialogue"]["a.asset"]["sha256"] = ""
    with pytest.raises(ValueError, match="invalid_source"):
        validate_dialogue(item, rows)


def test_cancel_and_second_choice_have_the_same_response_only_when_targets_match():
    item, rows = _case(
        [
            [{"options": [["出发", [1, 0]], ["等等", [3, 0]]]}],
            [{"confirm": [[2, 0], [3, 0]]}],
            [{"say": ["上车"]}, {"jump": [4, 0]}],
            [{"say": ["那下次吧"]}, {"jump": [4, 0]}],
            [{"say": ["散场"]}],
        ]
    )
    validate_dialogue(item, rows)
    for side in ("M", "F"):
        md = _render(item, rows, side)
        assert md.count("那下次吧") == md.count("散场") == 1
        assert md.index("选项 1 确认后") < md.index("上车") < md.index("等等")
        assert md.index("选项 2 或选项 1 取消确认后") < md.index("那下次吧")
        assert reading(item, rows, side)[-1]["_depth"] == 0
        proof = item["dialogue"]["a.asset"]
        assert choices_for_nodes(proof, side, [[4, 0]]) == ((),)
        assert choice_text(item, rows, side, choices_for_nodes(proof, side, [[2, 0]])) == "选「出发」 → 确认"
        assert (
            choice_text(item, rows, side, choices_for_nodes(proof, side, [[3, 0]]))
            == "选「出发」 → 取消 或 选「等等」"
        )


def test_reading_choice_needs_both_paths_and_keeps_actor_specific_action_order():
    script = [
        [{"options": [["现在", [1, 0]], ["再等等", [3, 0]]]}],
        [{"confirm": [[2, 0], [3, 0]]}],
        [{"say": []}, {"set": {"TalkChoosen": 1}}],
        [{"set": {"TalkChoosen": 0}}],
    ]
    item, rows = _case(script, [[{"say": ["其他路线"]}]])
    item["kind"] = "Chat"
    proof = item["dialogue"]["a.asset"]
    proof["city_marks"] = [[2, 0, "exit", 99]]
    answer = reading_decision(item, "M")
    assert answer["option"] == dict(at=[0, 0], choice=1, source_key="现在")
    assert answer["confirm"] == [1, 0] and not answer["next_call_verified"]
    assert [a["kind"] for a in answer["selected"]] == ["exit", "write"]
    assert answer["alternative"] == [dict(kind="write", at=[3, 0], name="TalkChoosen", value=0)]
    assert reading_decision(item, "F") is None
    view = View(_index(item), {}, "M", False, False, rows, story_reading=True)
    md = "\n".join(view.dialogue(item["id"]))
    assert "现在　*确认后转场*" in md and "再等等　*暂不转场*" in md
    assert "转场" not in _render(item, rows, "M")
    script[0][0]["options"].reverse()
    assert reading_decision(item, "M")["option"]["choice"] == 2
    for addr, node in [
        ((1, 0), {"confirm": [[3, 0], [2, 0]]}),
        ((1, 0), {"confirm": [[2, 0], [-1, -1]]}),
        ((2, 0), {"set": {"TalkChoosen": 1}}),
        ((3, 0), {"set": {"TimeGroup": 0}}),
        ((3, 0), {"set": {"TalkChoosen": 1}}),
    ]:
        s, n = addr
        save, script[s][n] = script[s][n], node
        assert reading_decision(item, "M") is None
        script[s][n] = save
    proof["city_marks"].append([3, 0, "exit", 99])
    assert reading_decision(item, "M") is None


def test_reading_choice_does_not_guess_from_silent_actions_or_unbound_options():
    item, _ = _case([
        [{"options": [["现在", [1, 0]], ["再等等", [-1, -1]]]}],
        [{"say": []}],
    ])
    item["kind"] = "Chat"
    proof = item["dialogue"]["a.asset"]
    proof["city_marks"] = [[1, 0, "exit", 42]]
    choice = reading_decision(item, "M")
    assert choice["alternative_unbound"] and not choice["alternative"]
    proof["sections"][0] = [{"confirm": [[1, 0], [2, 0]]}]
    proof["sections"].append([{"say": []}])
    assert "option" not in reading_decision(item, "M")
    proof["city_marks"] = []
    proof["sections"][1:] = [[{"set": {"GameCompleted": i}}] for i in (1, 0)]
    assert reading_decision(item, "M") is None


def test_render_preserves_censored_speech_as_literal_markdown():
    item, rows = _case([[{"say": ["我***！的**一定要**！"]}]])
    md = _render(item, rows, "M")
    assert r"我\*\*\*！的\*\*一定要\*\*！" in md


def test_legacy_separate_perform_paths_require_observed_pair_no_relabelling():
    item, rows = _case([[{"say": ["哥哥", "共用"]}]], [[{"say": ["妹妹", "共用"]}]])
    validate_dialogue(item, rows)
    assert voice_routes(item, rows) == {"哥哥": "M", "妹妹": "F"}
    assert [r["text"] for r in reading(item, rows, "F")] == ["妹妹", "共用"]
    del item["dialogue"]
    rows["妹妹"]["selected_variant"] = "M"
    assert voice_routes(item, rows) == {"哥哥": "M"}
    rows["妹妹"]["perform"]["occurrences"] = []
    rows["共用"]["perform"]["copy_of"] = "sibling"
    assert not voice_routes(item, rows)


def test_connect_only_after_full_validation_and_expose_skip_reasons(monkeypatch):
    item, rows = _case([[{"say": ["文本"]}]])
    proof = item.pop("dialogue")
    index = _index(item)
    monkeypatch.setattr("zzz_story.playback.dialogue.scan_dialogues", lambda *a: (proof, {}))
    connect_dialogues(index, None, list(rows.values()), [])
    assert item.pop("dialogue") == proof
    proof["a.asset"]["sections"][0].append({"jump": [0, 0]})
    connect_dialogues(index, None, [], list(rows.values()))
    assert "dialogue" not in item and item["dialogue_gap"] == "loop"
    assert index.diagnostics["dialogue"]["unprojected_media"] == {"loop": 1}


def test_read_real_node_field_names_and_section_addresses(monkeypatch):
    def node(kind, **kwargs):
        return Node("MoleMole." + kind + ", Logic", None, [Entry(k, v) for k, v in kwargs.items()])

    male = node("Item", value=1, bindSectionIndex=1, bindSubSectionIndex=0)
    female = node("Item", value=2, bindSectionIndex=2, bindSubSectionIndex=1)
    cond = node(
        "GalConditionNode", conditionKey="Gender", conditionList=Node(None, None, [Entry(None, [female, male])])
    )
    popup = node("MainCityChatShowConfirmPopupNode", OnConfirmNext=female, OnCancelNext=male)
    say = node("GalPlayStoryNode", dialogueKey="确认", sectionIdx=2, subSectionIdx=1)
    parts = [[cond], [popup], [node("GalActionPlayNode"), say]]
    monkeypatch.setattr(dialogue_nodes, "story_sections", lambda data: ("name", parts))
    assert dialogue_nodes.dialogue_nodes(b"") == [
        [{"gender": {"M": [1, 0], "F": [2, 1]}}],
        [{"confirm": [[2, 1], [1, 0]]}],
        [{"say": []}, {"say": ["确认"]}],
    ]
    parts[2].reverse()
    with pytest.raises(OdinError, match="address_mismatch"):
        dialogue_nodes.dialogue_nodes(b"")
    parts[0].append(say)
    with pytest.raises(OdinError, match="instruction_after_branch"):
        dialogue_nodes.dialogue_nodes(b"")


def test_duplicate_container_or_broken_optional_block_is_not_used(monkeypatch):
    fake = SimpleNamespace(
        locate=lambda paths: {1: paths}, cabs=lambda block: [("cab", "storySections".encode("utf-16le"))]
    )
    monkeypatch.setattr(dialogue_nodes, "perform_objects", lambda *a, **k: [("x", 1, b"a"), ("x", 2, b"b")])
    monkeypatch.setattr(dialogue_nodes, "dialogue_nodes", lambda raw, **kwargs: [[{"say": ["同名"]}]])
    result, report = dialogue_nodes.scan_dialogues(fake, {"x"})
    assert not result and report["skipped"]["duplicate_container_entry"] == 1

    def fail(*args):
        raise MhyError("bad block")

    monkeypatch.setattr("zzz_story.sources.playback_resources._verified", fail)
    resources = Resources((), {}, None, "hash")
    assert not list(resources.cabs(1)) and resources.missing == {"Blocks/1.blk"}


def _control(*, equality=False, output="Specials", key_link=0, callback="OnUIClose"):
    nodes = [
        Action(1, "OnSuiteReady", (), (Pin(15, "Out", 21),)),
        Action(
            2,
            "StartChatNew",
            (Pin(21, "In"), Pin(22, "ChatId", value=7)),
            (Pin(25, callback, 61), Pin(26, output)),
        ),
        Action(
            3,
            "GetDictionaryValueNode",
            (Pin(31, "Dictionary", 26), Pin(32, "Key", key_link, "EnterQuest")),
            (Pin(35, "Result"),),
        ),
        Action(4, "AsInt32Node", (Pin(41, "Value", 35),), (Pin(45, "Result"),)),
        Action(5, "Equal_Int", (Pin(51, "Param1", 35), Pin(52, "Param2", value=1)), (Pin(55, "Result"),)),
        Action(6, "IfNode", (Pin(61, "In"), Pin(62, "Condition", 55)), (Pin(65, "OnTrue", 71),))
        if equality
        else Action(
            6,
            "Switch_IntNode",
            (Pin(61, "In"), Pin(62, "Value", 45), Pin(63, "SwitchList", value=[1, 0])),
            (Pin(65, "1", 71),),
        ),
        Action(7, "StartOngoing", (Pin(71, "In"), Pin(72, "OngoingGroupID", value=42))),
    ]
    flow = trace_graph(Graph("test", {n.id: n for n in nodes}), Suite(17, 3, "test", (), ()))
    return flow, {n["id"]: n for n in flow["nodes"]}


def _confirmation():
    return _case(
        [
            [{"options": [["闲聊", [1, 0]], ["不闲聊", [1, 0]]]}],
            [{"options": [["走吧", [2, 0]], ["再等等", [4, 0]]]}],
            [{"confirm": [[3, 0], [4, 0]]}],
            [{"set": {"EnterQuest": 1}}, {"say": ["扶起"]}],
            [{"set": {"EnterQuest": 0}}],
        ]
    )


@pytest.mark.parametrize("equality", [True, False])
def test_choice_changes_subsequent_performance_only_on_matching_exit(equality):
    item, rows = _confirmation()
    flow, nodes = _control(equality=equality)
    test = nodes[6]
    check_binding(test, nodes)
    event = Event("completion", flow, flow["paths"][0], 0)
    piece = Passage([event], [nodes[2], nodes[7]])
    index = _index(item)
    index.flows = {"f": flow}
    assert outcome_counts(index) == {"dialogue_result_tests": 1, "dialogue_result_choices": 1}
    assert continuation_notes(piece, index.media, rows, "F") == {2: "选「走吧」 → 确认"}
    assert not continuation_notes(piece, index.media, rows, None)
    assert "2.Specials[EnterQuest]" in path_text(event)
    opposite = copy.deepcopy(event.path)
    opposite["edges"][-1][1] = "OnFalse" if equality else "0"
    alternative = Event("completion", flow, opposite, 1)
    assert continuation_notes(Passage([alternative], piece.nodes), index.media, rows, "F") == {
        2: "选「走吧」 → 取消 或 选「再等等」"
    }
    piece.events.append(alternative)
    assert not continuation_notes(piece, index.media, rows, "F")
    test["dialogue_result"]["operations"][0]["input"] = 999
    with pytest.raises(ValueError, match="对话结果与脚本引脚"):
        check_binding(test, nodes)


def test_incomplete_unbound_or_overwritten_specials_cannot_imply_a_choice():
    _, nodes = _control()
    item, _ = _confirmation()
    sections = item["dialogue"]["a.asset"]["sections"]
    sections[4][0] = {"say": []}
    assert choices_for_exit(item, "F", nodes[6], "1") is None
    sections[4][0] = {"set": {"Other": 1}}
    assert choices_for_exit(item, "F", nodes[6], "1") is None
    sections[4][0] = {"set": {"EnterQuest": 1}}
    assert choices_for_exit(item, "F", nodes[6], "1") == ((),)
    sections[4].append({"set": {"EnterQuest": 0}})
    assert choices_for_exit(item, "F", nodes[6], "1") == ((((1, 0), 0), ((2, 0), 0)),)
    assert choices_for_exit(item, "F", nodes[6], "99") is None
    sections[1][0]["options"][1][1] = [-1, -1]
    assert choices_for_exit(item, "F", nodes[6], "1") is None


def test_no_result_binding_across_independent_events_or_unverified_data_pins():
    for changes in ({"output": "Other"}, {"key_link": 25}, {"callback": "FlowOut"}):
        flow, nodes = _control(**changes)
        assert not list(path_tests(nodes, flow["paths"][0]))
    flow, nodes = _control()
    detached = {"nodes": [6, 7], "edges": flow["paths"][0]["edges"][-1:]}
    assert not list(path_tests(nodes, detached))


def test_only_explicit_named_integer_specials_are_writes(monkeypatch):
    values = [Node("key", 1, [Entry("Name", "EnterQuest"), Entry("Value", 1)])]
    write = Node("MainCityChatSetSpecialsNode", 2, [Entry("Specials", Node(None, None, [Entry(None, values)]))])
    monkeypatch.setattr(dialogue_nodes, "story_sections", lambda b: ("chat", [[write]]))
    assert dialogue_nodes.dialogue_nodes(b"") == [[{"set": {"EnterQuest": 1}}]]
    values[0].entries[0].value = ""
    assert dialogue_nodes.dialogue_nodes(b"") == [[{"say": []}]]
    values[0].entries[1].value = True
    with pytest.raises(OdinError, match="invalid_result_value"):
        dialogue_nodes.dialogue_nodes(b"")
