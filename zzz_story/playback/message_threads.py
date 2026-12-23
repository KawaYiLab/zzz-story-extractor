"""Bind explicit chat UI requests to the package's existing SMS audit records."""

from __future__ import annotations

from collections import defaultdict

from ..filecfg import CommonFields, MessageFields, field_value

MESSAGES = "lore/interknot/message-config-audit.jsonl"
_SLOTS = {
    "message": MessageFields.TEXT,
    "option_1": MessageFields.OPTION_1,
    "option_2": MessageFields.OPTION_2,
}


def _supported(events: list[dict]) -> bool:
    """Display only complete, monotonically grouped exchanges without reply-specific branches."""
    previous = last_id = 0
    waiting = False
    for row in events:
        config = row["config_row"]
        section, key = row["section"], row["config_id"]
        if (
            type(section) is not int
            or section != (previous + 1 if waiting or not previous else previous)
            or section < 1
            or type(key) is not int
            or key <= last_id
            or key != field_value(config, CommonFields.ID)
            or str(field_value(config, MessageFields.THREAD)) != row["thread_id"]
            or section != field_value(config, MessageFields.SECTION)
        ):
            return False
        refs = row["references"]
        roles = [r["role"] for r in refs]
        if (
            roles not in (["message"], ["option_1"], ["option_1", "option_2"])
            or config.get(MessageFields.NEXT_34, 0)
            or roles != [name for name, field in _SLOTS.items() if field_value(config, field)]
            or any(field_value(config, field) for field in (MessageFields.REPLY_1, MessageFields.REPLY_2))
        ):
            return False
        # Only inline the conversation when each offered reply goes to the
        # same, immediately following section. Older schemas fail closed.
        for pos, name in enumerate((MessageFields.NEXT_1_34, MessageFields.NEXT_2_34), 1):
            expected = section + 1 if f"option_{pos}" in roles else 0
            if config.get(name, 0) != expected:
                return False
        waiting = roles[0] != "message"
        if waiting and (previous != section or row.get("sender_ids") != [0, 0]):
            return False
        previous, last_id = section, key
        for ref in refs:
            if (
                ref.get("status") != "text"
                or not ref.get("text")
                or field_value(config, _SLOTS[ref["role"]]) != ref["source_key"]
            ):
                return False
        if refs[0]["role"] == "message":
            a, b = (field_value(config, field) for field in (MessageFields.SENDER_1, MessageFields.SENDER_2))
            if (
                not a
                or a != b
                or row["sender_ids"] != [a, b]
                or not row.get("sender")
                or row["sender_source"] != "message_config_identity"
                or {c["name"] for c in row["sender_candidates"] if c["id"] == a} != {row["sender"]}
            ):
                return False
    return bool(events) and not waiting


def read_threads(reader, media) -> dict[int, list[dict]]:
    requested = {
        n["message"][0]
        for item in media
        for proof in item.get("dialogue", {}).values()
        for section in proof["sections"]
        for n in section
        if "message" in n
    }
    if not requested:
        return {}
    groups = defaultdict(list)
    ids = {str(n): n for n in requested}
    if not reader.has_member(MESSAGES):
        return {}
    for row in reader.rows(MESSAGES):
        if (group := ids.get(row.get("thread_id"))) is not None:
            groups[group].append(row)
    return {number: events for number, events in groups.items() if _supported(events)}


def sms_rows(events: list[dict], side: str | None):
    """Keep reply candidates as alternatives; do not generate an answer for the player."""
    for event in events:
        for ref in event["references"]:
            role = ref["role"]
            speaker = event["sender"] if role == "message" else "可选回复 " + role[-1]
            text = (ref.get("text_variants") or {}).get(side, ref["text"])
            yield speaker, text
