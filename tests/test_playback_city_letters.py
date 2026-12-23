"""Two independent sources are required for task SMS. No sorting across sections."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.filecfg import CommonFields
from zzz_story.filecfg import MessageFields as M
from zzz_story.playback.city_letters import (
    _source,
    audit_invitations,
    read_letter,
    review_letter,
)
from zzz_story.sources.city_progress import _pair, check_progress, thread_digest


def _event(i, section, *, go=0, choices=(), contact=81):
    sender = 0 if choices else contact
    name = None if choices or sender == 999 else "来信人"
    data = {
        CommonFields.ID: i,
        M.THREAD: 24,
        M.SENDER_1: sender,
        M.SENDER_2: sender,
        M.SECTION: section,
        M.CHOICE_34: int(bool(choices)),
        M.NEXT_34: go,
        M.NEXT_1_34: 0,
        M.NEXT_2_34: 0,
        M.TEXT: "",
        M.OPTION_1: "",
        M.OPTION_2: "",
        M.REPLY_1: "",
        M.REPLY_2: "",
    }
    refs = []

    def field(role, key):
        value = f"{role}-{i}"
        data[key] = value
        refs.append({"role": role, "status": "text", "source_key": value, "text": value})

    if choices:
        data[M.NEXT_1_34], data[M.NEXT_2_34] = choices
        field("option_1", M.OPTION_1)
        field("option_2", M.OPTION_2)
        field("reply_1", M.REPLY_1)
    else:
        field("message", M.TEXT)
    return {
        "config_row": data,
        "section": section,
        "thread_id": "24",
        "config_id": i,
        "sender": name,
        "sender_ids": [sender, sender],
        "sender_candidates": [{"id": sender, "name": name}],
        "sender_source": "message_config_identity" if name else "none",
        "references": refs,
    }


def _thread(rows, contact=81):
    return {"group": 24, "contact": contact, "script_sha256": thread_digest([_source(row) for row in rows])}


def _branch():
    return [_event(11, 1), _event(13, 1, choices=(2, 3)), _event(14, 2, go=4), _event(15, 4), _event(16, 3, go=4)]


def test_jump_order_reunites_branches_and_preserves_sent_text():
    rows = _branch()
    output = read_letter(rows, _thread(rows), {}, "F")
    assert [v["config"] for v in output] == [11, 13, 14, 13, 16, 15]
    assert [v["depth"] for v in output] == [0, 0, 1, 0, 1, 0]
    assert output[1]["text"] == "option_1-13" and output[1]["reply"] == "reply_1-13"
    assert output[-1]["text"] == "message-15"


def _invitation():
    end = _event(4, 3)
    end["config_row"].update({M.CHOICE_34: 3, M.TEXT: ""})
    end["references"] = []
    return [_event(1, 1, choices=(2, 2)), _event(2, 2), _event(3, 2, choices=(3, 3)), end]


def test_invitation_audit_rechecks_the_message_member_without_including_any_dialogue():
    rows = _invitation()
    reader = SimpleNamespace(has_member=lambda _: True, rows=lambda _: iter(rows))
    steps = {
        10: {"partner_invite": dict(**_thread(rows), name="来信人", terminal=4, meeting=11)},
        11: {"partner_visit": {"parent": 20, "memory": {"media": "perform:3"}}},
    }
    report = audit_invitations(reader, steps, {10: {}})
    assert report["10"]["routes"] == {s: {"messages": 1, "choices": 4} for s in ("F", "M")}
    assert "来信人" not in str(report) and "message-" not in str(report)
    assert not audit_invitations(reader, {}, {})
    rows[1]["sender"] = "别人"
    with pytest.raises(ValueError, match="消息审计"):
        audit_invitations(reader, steps, {10: {}})
    reader.has_member = lambda _: False
    with pytest.raises(ValueError, match="消息审计"):
        audit_invitations(reader, steps, {10: {}})


def test_empty_terminal_control_is_neither_a_reply_nor_a_branch():
    rows = _invitation()
    assert not read_letter(rows, _thread(rows), {}, "F")
    invite = dict(**_thread(rows), name="来信人", terminal=4)
    for side in ("F", "M"):
        result = read_letter(rows, invite, {}, side)
        assert [r["config"] for r in result] == [1, 1, 2, 3, 3]
        assert not any(r.get("unbound") for r in result)


@pytest.mark.parametrize("reason", ["sender", "text", "skip", "mode", "reply", "control", "different_end"])
def test_terminal_control_requires_two_verified_incoming_replies(reason):
    rows = _invitation()
    if reason == "sender":
        rows[3]["sender"] = "other"
    elif reason == "text":
        rows[3] = _event(4, 3)
    elif reason == "mode":
        rows[3]["config_row"][M.CHOICE_34] = 4
    elif reason == "reply":
        rows[2]["config_row"][M.NEXT_2_34] = 4
    elif reason == "skip":
        rows[3]["config_row"][M.NEXT_34] = 5
    elif reason == "control":
        rows.append(_event(7, 4))
    link = dict(**_thread(rows), name="来信人", terminal=5 if reason == "different_end" else 4)
    assert not read_letter(rows, link, {}, "F")


def test_review_keeps_both_replies_before_a_shared_missing_endpoint():
    rows = [_event(1, 1), _event(2, 1, choices=(2, 3)), _event(3, 2, go=4), _event(4, 3, go=4)]
    assert not read_letter(rows, _thread(rows), {}, "F")
    data = review_letter(rows, _thread(rows), "F")
    assert [r["config"] for r in data["route"]] == [1, 2, 3, 2, 4]
    assert [r["open_to"] for r in data["route"] if "open_to" in r] == [4, 4]
    assert not data["detached"]
    rows[-1]["config_row"][M.NEXT_34] = 5
    assert not review_letter(rows, _thread(rows), "M")


def test_review_never_stitches_a_detached_duplicate_onto_the_last_message():
    rows = [*_branch(), _event(24, 5)]
    assert not review_letter(rows, _thread(rows), "M")
    rows[-1]["references"][0]["text"] = "message-15"
    assert not read_letter(rows, _thread(rows), {}, "F")
    data = review_letter(rows, _thread(rows), "M")
    assert [r["config"] for r in data["detached"]] == [24]
    assert [r["config"] for r in data["route"]].count(15) == 1
    assert all(r["config"] != 24 for r in data["route"])
    rows[-1]["sender_ids"] = [17, 17]
    assert not review_letter(rows, _thread(rows), "M")


@pytest.mark.parametrize(
    "failure",
    [
        "cycle",
        "hole",
        "orphan",
        "extra",
        "duplicate",
        "sender",
        "digest",
        "identity",
        "source",
        "thread",
        "missing",
    ],
)
def test_inconsistent_data_does_not_create_a_message_script(failure):
    rows = _branch()
    original = _thread(rows)
    if failure == "cycle":
        rows[2]["config_row"][M.NEXT_34] = 1
    elif failure == "hole":
        rows[1]["config_row"][M.NEXT_1_34] = 7
    elif failure == "orphan":
        rows.append(_event(20, 5))
    elif failure == "extra":
        rows.append(_event(20, 2))
    elif failure == "duplicate":
        rows.append(deepcopy(rows[1]))
    elif failure == "sender":
        rows[2]["sender_ids"] = [3, 3]
    elif failure == "digest":
        rows[-1]["config_row"][M.NEXT_34] = 0
    elif failure == "identity":
        rows[0]["sender"] = "其他人"
    elif failure == "source":
        rows[1]["references"][0]["source_key"] = "bad"
    elif failure == "thread":
        rows[1]["thread_id"] = "25"
    else:
        rows[2]["references"][0]["status"] = "missing"
    assert not read_letter(rows, original if failure == "digest" else _thread(rows), {}, "M")


def test_anonymous_sender_only_gets_a_name_from_both_quest_variants():
    rows = [_event(1, 1, contact=999)]
    link = _thread(rows, 999)
    quest = {"target": "查看{F#哲}{M#铃}发来的消息"}
    assert read_letter(rows, link, quest, "F")[0]["sender"] == "哲"
    assert read_letter(rows, link, quest, "M")[0]["sender"] == "铃"
    assert not read_letter(rows, link, {"target": "查看哲发来的消息"}, "F")
    assert not read_letter(rows, link, {}, "M")


def test_street_message_matches_both_names_only_in_a_manual_comparison():
    rows = [_event(1, 1, contact=999)]
    link = _thread(rows, 999)
    quest = {"target": "{M#铃}{F#哲}发来了私信，去街角找{M#她}{F#他}吧"}
    for route, sender in (("F", "哲"), ("M", "铃")):
        assert not read_letter(rows, link, quest, route)
        assert not review_letter(rows, link, route)
        assert review_letter(rows, link, route, quest=quest)["route"][0]["sender"] == sender
    quest["target"] = "哲发来了私信，去街角找他吧"
    assert not review_letter(rows, link, "F", quest=quest)


def test_guide_rejects_other_quest_chain_and_letter_directions_are_independent():
    steps = {n: {"parent": 7, "chain": 9, "offset": n - 1} for n in (1, 2, 3)}
    guide = {"group": 42, "condition": 8, "page": "Page", "gate": {"id": 9, "step": 1, "state": 3, "kind": 3014}}
    assert _pair(guide, 2, steps) and not _pair(guide, 3, steps)
    steps[2]["chain"] = 10
    assert not _pair(guide, 2, steps)
    steps[1].update(
        city_letters=[{**_thread(_branch()), "gate": {"id": 4, "step": 1, "state": 1, "kind": 3014}}],
        completion={
            "logic": "single",
            "terms": [{"id": 3, "kind": 3061, "arguments": "LetterGroupID:24|Status:2"}],
        },
    )
    index = SimpleNamespace(
        steps=steps,
        diagnostics={
            "data": {"tables": {"MessageConfig": {}, "MessageGroupConfig": {}}},
            "city_letters": {"steps": 1},
        },
    )
    check_progress(index)
    ref = steps[1]["city_letters"][0]
    ref["gate"]["step"] = 2
    with pytest.raises(ValueError, match="开放"):
        check_progress(index)
    del ref["gate"]
    ref["required"] = {"id": 3, "status": 2}
    check_progress(index)
    ref["group"] = 28
    with pytest.raises(ValueError, match="完成"):
        check_progress(index)
