from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.filecfg import CommonFields, MessageFields
from zzz_story.odin import Entry, Node, OdinError
from zzz_story.playback.message_threads import _supported, read_threads, sms_rows
from zzz_story.sources import dialogue_nodes


def _node(kind, **values):
    return Node("Test." + kind + ", Logic", None, [Entry(k, v) for k, v in values.items()])


def _sequence(*values):
    return Node(None, None, [Entry(None, list(values))])


def test_script_preserves_message_open_and_sync_separately(monkeypatch):
    ui = _node(
        "MainCityChatShowUINode",
        Config=_node("MainCityChatShowMessageConfig", MessageGroupId=50),
        transitionList=_sequence(_node("Branch", bindSectionIndex=1, bindSubSectionIndex=0)),
    )
    sync = _node(
        "MainCityChatSyncServerDataNode", Config=_node("MainCityChatSyncMessageConfig", MessageGroupId=50)
    )
    close = _node("MainCityChatSetExitChatTransitionNode", TransitionID=603)
    sections = [[ui], [close, sync]]
    monkeypatch.setattr(dialogue_nodes, "story_sections", lambda _: ("name", sections))
    assert dialogue_nodes.dialogue_nodes(b"") == [[{"message": [50, [[1, 0]]]}], [{"say": []}, {"sync": 50}]]
    sections[1][-1] = _node("MainCityChatPlayStoryNode", dialogueKey="wrong")
    with pytest.raises(OdinError, match="instruction_after_branch"):
        dialogue_nodes.dialogue_nodes(b"")
    sections[1] = [_node("MainCityChatSyncServerDataNode", Config=_node("Unknown", MessageGroupId=50))]
    with pytest.raises(OdinError, match="unsupported_sync"):
        dialogue_nodes.dialogue_nodes(b"")


def _event():
    return {
        "thread_id": "421",
        "config_id": 90,
        "section": 1,
        "sender": "甲",
        "sender_ids": [4, 4],
        "sender_source": "message_config_identity",
        "sender_candidates": [{"id": 4, "name": "甲"}],
        "config_row": {
            MessageFields.THREAD: 421,
            CommonFields.ID: 90,
            MessageFields.SECTION: 1,
            MessageFields.SENDER_1: 4,
            MessageFields.SENDER_2: 4,
            MessageFields.TEXT: "intro",
        },
        "references": [
            {
                "role": "message",
                "source_key": "intro",
                "status": "text",
                "text": "你好",
                "text_variants": {"F": "铃，你好", "M": "哲，你好"},
            }
        ],
    }


def test_only_an_explicit_open_request_loads_the_matching_thread_and_side():
    rows = [_event(), {**_event(), "thread_id": "4211"}]
    reader = SimpleNamespace(rows=lambda _: iter(rows), has_member=lambda _: True)
    sections = [[{"sync": 421}]]
    items = [{"dialogue": {"p": {"sections": sections}}}]
    assert not read_threads(reader, items)
    sections.append([{"message": [421, [[0, 0]]]}])
    result = read_threads(reader, items)
    assert list(sms_rows(result[421], "M")) == [("甲", "哲，你好")]
    assert list(sms_rows(result[421], "F")) == [("甲", "铃，你好")]
    assert not read_threads(SimpleNamespace(has_member=lambda _: False), items)


def test_sms_options_require_both_paths_to_land_on_the_next_actual_section():
    ask, choices, end = _event(), _event(), _event()
    for number, row in enumerate((choices, end), 91):
        row["config_id"] = row["config_row"][CommonFields.ID] = number
    end["section"] = end["config_row"][MessageFields.SECTION] = 2
    choices.update(sender=None, sender_ids=[0, 0])
    config = choices["config_row"]
    for key in (MessageFields.SENDER_1, MessageFields.SENDER_2):
        config[key] = 0
    config[MessageFields.TEXT] = ""
    config[MessageFields.OPTION_1], config[MessageFields.OPTION_2] = "x", "y"
    config[MessageFields.NEXT_1_34] = config[MessageFields.NEXT_2_34] = 2
    choices["references"] = [
        {"role": f"option_{i}", "source_key": k, "status": "text", "text": k} for i, k in enumerate(("x", "y"), 1)
    ]
    rows = [ask, choices, end]
    assert _supported(rows)
    for broken in ([ask, end], [ask, choices], [choices, end], [end, choices, ask]):
        assert not _supported(broken)
    for key, value in (
        (MessageFields.NEXT_1_34, 3),
        (MessageFields.NEXT_2_34, 1),
        (MessageFields.NEXT_1_34, 0),
        (MessageFields.REPLY_2, "hidden"),
    ):
        copy = deepcopy(rows)
        copy[1]["config_row"][key] = value
        assert not _supported(copy)
    choices["references"].pop()
    assert not _supported(rows)


@pytest.mark.parametrize("invalid", ["section", "sender", "conflict", "reply", "duplicate", "source", "thread"])
def test_ambiguous_sms_does_not_become_dialogue(invalid):
    row = _event()
    rows = [row]
    if invalid == "sender":
        row["sender"] = "乙"
    if invalid == "section":
        row["config_row"][MessageFields.SECTION] = row["section"] = 2
    if invalid == "conflict":
        row["config_row"][MessageFields.SENDER_2] = 2
    if invalid == "reply":
        row["references"][0]["role"] = "reply_1"
    if invalid == "duplicate":
        rows.append(deepcopy(row))
    if invalid == "source":
        row["references"][0]["source_key"] = "alt"
    if invalid == "thread":
        row["config_row"][MessageFields.THREAD] = 7
    reader = SimpleNamespace(rows=lambda _: iter(rows), has_member=lambda _: True)
    assert not read_threads(reader, [{"dialogue": {"p": {"sections": [[{"message": [421, [[0, 0]]]}]]}}}])
