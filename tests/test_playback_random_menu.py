"""A two-stage city puzzle with multiple menus and explicit return targets."""

from copy import deepcopy

import pytest

from zzz_story.odin import Entry, Node, OdinError
from zzz_story.playback.preview import line_text
from zzz_story.playback.random_menu import menu_reading
from zzz_story.playback.voice import reading
from zzz_story.sources import dialogue_nodes


def _node(name, **args):
    return Node("MoleMole.GalGame.MainCityChat" + name + ", Logic", None, [Entry(k, v) for k, v in args.items()])


def _list(*entries):
    return Node(None, None, [Entry(None, list(entries))])


def test_random_nodes_are_opt_in_and_must_terminate_a_section(monkeypatch):
    draw = _node("RandomNextNode", nextList=_list(_node("BranchItem", bindSectionIndex=1, bindSubSectionIndex=0)))
    option = _node("RandomChoiceDisplayItem", textKey="x", bindSectionIndex=0, bindSubSectionIndex=1, groupId=3)
    menu = _node("RandomChoiceNode", transitionList=_list(option))
    parts = [[draw], [menu]]
    monkeypatch.setattr(dialogue_nodes, "story_sections", lambda _: ("script", parts))
    with pytest.raises(OdinError, match="unsupported"):
        dialogue_nodes.dialogue_nodes(b"")
    assert dialogue_nodes.dialogue_nodes(b"", menus=True) == [
        [{"random": [[1, 0]]}],
        [{"shuffle": [["x", [0, 1], 3]]}],
    ]
    parts[0].append(menu)
    with pytest.raises(OdinError, match="instruction_after_random"):
        dialogue_nodes.dialogue_nodes(b"", menus=True)
    parts[0] = [_node("RandomNextNode", nextList=_list(option))]
    with pytest.raises(OdinError, match="invalid_random_branch"):
        dialogue_nodes.dialogue_nodes(b"", menus=True)
    parts[0] = [_node("RandomChoiceNode", transitionList=_list(draw))]
    with pytest.raises(OdinError, match="invalid_random_choice"):
        dialogue_nodes.dialogue_nodes(b"", menus=True)


@pytest.fixture
def puzzle():
    # Section order deliberately differs from playback. The two menus place
    # the same winning digits in different groups and at different offsets.
    def draw(first, second):
        return {"random": [[first, 0], [second, 0]]}

    def page(digits, passed, failed, back, swap=False):
        pairs = [[digits[0], [passed, 0], 1], [digits[1], [failed, 0], 2]]
        if swap:
            pairs.reverse()
            pairs[0][-1], pairs[1][-1] = 1, 2
        return [{"shuffle": [*pairs, [back, [0, 1], 3]]}]

    parts = [
        [
            {"say": []},
            {"say": ["begin"]},
            {"say": ["question"]},
            {"options": [["input", [3, 0]], ["read", [1, 0]]]},
        ],
        [{"say": ["tip"]}, {"set": {"TalkChoosen1": 0}}],
        [{"set": {"TalkChoosen1": 1}}, {"say": ["pass"]}],
        [{"say": ["first"]}, draw(8, 7)],
        [{"set": {"TalkChoosen1": 0}}, {"say": ["fail"]}],
        [{"say": ["second"]}, draw(9, 10)],
        [{"say": ["second"]}, draw(11, 12)],
        page(("679", "112"), 6, 5, "prev", True),
        page(("679", "111"), 6, 5, "prev"),
        page(("012", "991"), 4, 4, "main"),
        page(("012", "990"), 4, 4, "main", True),
        page(("012", "991"), 2, 4, "main"),
        page(("012", "990"), 2, 4, "main", True),
    ]
    rows = {}
    types = {"say": "PlayStoryNode", "options": "TransitionDisplayItem", "shuffle": "RandomChoiceDisplayItem"}
    for s, section in enumerate(parts):
        for n, node in enumerate(section):
            kind, values = next(iter(node.items()))
            if kind not in types:
                continue
            for key in values if kind == "say" else [branch[0] for branch in values]:
                row = rows.setdefault(
                    "line_" + key,
                    {
                        "line_id": "line_" + key,
                        "source_key": key,
                        "text": key,
                        "line_type": "unknown",
                        "perform": {"occurrences": []},
                    },
                )
                row["perform"]["occurrences"].append(
                    {
                        "asset": "city",
                        "section": s,
                        "node": n,
                        "node_type": "MainCityChat" + types[kind],
                        "text_field": "dialogueKey" if kind == "say" else "textKey",
                        "is_option": kind == "options",
                        "hide_name": key == "first",
                    }
                )
    rows["line_first"]["speaker"] = "隐藏"
    rows["line_second"]["speaker"] = "甲"
    rows["line_012"]["_focus"] = True
    item = {
        "kind": "Chat",
        "special_tape": 9,
        "assets": {"M": "city", "F": "city"},
        "lines": sorted(rows),
        "random_menu": {"sections": parts, "block": 7, "cab": "demo", "object": -8, "sha256": "b" * 64},
    }
    return item, rows


def test_two_stage_menu_uses_actual_branches_and_displays_each_source_once(puzzle):
    item, rows = puzzle
    original = deepcopy(puzzle)
    result = reading(item, rows, "M")
    assert result == reading(item, rows, "F") == reading(item, rows, None)
    assert [row["text"] for row in result] == [
        "begin",
        "question",
        "input",
        "first",
        "679",
        "111",
        "112",
        "prev",
        "second",
        "012",
        "991",
        "990",
        "main",
        "pass",
        "fail",
        "read",
        "tip",
    ]
    assert [r["line_id"] for r in result if r.get("_choice")] == ["line_input", "line_read"]
    assert [r["line_id"] for r in result if r.get("_focus")] == ["line_012"]
    text = "".join(line_text(result))
    assert "先选「679」，再选「012」" in text and "其他数字组合" in text
    assert text.count("随机菜单 1 独有") == text.count("随机菜单 2 独有") == 2
    assert text.count("回到开头的说明") == 2 and "隐藏" not in text
    assert text.index("先选") < text.index("pass") < text.index("其他数字组合") < text.index("fail")
    assert puzzle == original


@pytest.mark.parametrize(
    "section,node,field,path,value",
    [
        (3, 1, "random", [0], [-1, 0]),  # Unbound destinations must not select the last section.
        (3, 1, "random", [1], [8, 0]),  # Duplicate menu.
        (7, 0, "shuffle", [1, 1], [5, 0]),  # Correct digits now fail in one menu.
        (7, 0, "shuffle", [2, 1], [0, 2]),  # The return skips the opening line.
        (7, 0, "shuffle", [2, 1], [0, True]),
        (7, 0, "shuffle", [2, 2], 1),  # A return mixed into a numeric group.
        (9, 0, "shuffle", [0, 1], [2, 0]),  # Success possible after the wrong first input.
        (9, 0, "shuffle", [0, 2], 2),  # Fallback presents a different menu.
        (11, 0, "shuffle", [1, 1], [2, 0]),  # Another digit pair also works.
        (2, 0, "set", ["TalkChoosen1"], True),
        (4, 0, "set", ["TalkChoosen1"], 1),
        (1, 1, "set", ["TalkChoosen1"], 1),
    ],
)
def test_rejects_unproven_combinations_and_returns(puzzle, section, node, field, path, value):
    item, rows = puzzle
    target = item["random_menu"]["sections"][section][node][field]
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    with pytest.raises(ValueError, match="invalid_random_menu"):
        menu_reading(item, rows)


@pytest.mark.parametrize(
    "change",
    [
        lambda i, r: i["assets"].update(F="other"),
        lambda i, r: i["random_menu"].update(sha256="x" * 64),
        lambda i, r: i["random_menu"]["sections"].append([{"say": []}]),
        lambda i, r: r["line_012"]["perform"]["occurrences"].pop(),
        lambda i, r: r["line_second"]["perform"]["occurrences"][0].update(hide_name=True),
        lambda i, r: r["line_111"]["perform"]["occurrences"][0].update(
            node_type="MainCityChatTransitionDisplayItem"
        ),
        lambda i, r: r["line_input"]["perform"]["occurrences"][0].update(is_option=False),
        lambda i, r: r["line_679"].update(selected_variant="M"),
        lambda i, r: r["line_111"].update(text="679"),
        lambda i, r: r["line_112"].update(text="01"),
        lambda i, r: r.pop("line_tip"),
    ],
)
def test_every_address_and_source_must_be_covered(puzzle, change):
    item, rows = puzzle
    change(item, rows)
    with pytest.raises(ValueError, match="invalid_random_menu"):
        menu_reading(item, rows)
