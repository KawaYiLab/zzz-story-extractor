"""Render task-related messages by explicit section jumps, separately from chat UI opens."""

from __future__ import annotations

from collections import defaultdict

from ..clean import clean_text
from ..filecfg import CommonFields, field_value
from ..filecfg import MessageFields as M
from ..sources.city_progress import thread_digest
from .message_threads import MESSAGES

_FIELDS = {
    "message": M.TEXT,
    "option_1": M.OPTION_1,
    "reply_1": M.REPLY_1,
    "option_2": M.OPTION_2,
    "reply_2": M.REPLY_2,
}
_JUMPS = (M.CHOICE_34, M.NEXT_34, M.NEXT_1_34, M.NEXT_2_34)


def _source(row):
    cfg = row["config_row"]
    return (
        [field_value(cfg, key) for key in (CommonFields.ID, M.SENDER_1, M.SENDER_2, M.SECTION)]
        + [cfg.get(key) for key in _JUMPS]
        + [field_value(cfg, key) for key in _FIELDS.values()]
    )


def _speaker(event, link, quest, side, *, review=False):
    contact = event["sender_ids"][0] if link.get("group_chat") else link["contact"]
    if not contact or event["sender_ids"] != [contact, contact]:
        return None
    names = {c["name"] for c in event["sender_candidates"] if c["id"] == contact}
    if names == {event["sender"]} and event["sender"] and event["sender_source"] == "message_config_identity":
        return event["sender"]
    if link.get("group_chat"):
        # Group membership identifies neither an unnamed member nor the current protagonist.
        return "未署名" if contact == 999 and names == {None} and not event.get("sender") else None
    # The shared contact has no display name. Require both task variants to
    # explicitly name the other protagonist. Never assign this ID globally.
    family = {"F": "哲", "M": "铃"}
    if contact != 999 or names != {None} or event.get("sender"):
        return None
    targets = {s: clean_text(quest.get("target", ""), s).text for s in family}
    if all(targets[s] == f"查看{family[s]}发来的消息" for s in family):
        return family[side]
    if review and targets == {"F": "哲发来了私信，去街角找他吧", "M": "铃发来了私信，去街角找她吧"}:
        return family[side]
    return None


def _text(ref, side):
    return (ref.get("text_variants") or {}).get(side, ref["text"])


def _sections(rows, link, quest, side, *, review=False):
    if not rows or thread_digest([_source(row) for row in rows]) != link["script_sha256"]:
        return None
    if "terminal" in link and rows[-1]["config_id"] != link["terminal"]:
        return None
    sections = defaultdict(list)
    successors = {}
    previous = 0
    for row in rows:
        config = row["config_row"]
        section = row["section"]
        key = row["config_id"]
        refs = {ref["role"]: ref for ref in row["references"]}
        if (
            type(key) is not int
            or key <= previous
            or key != field_value(config, CommonFields.ID)
            or field_value(config, M.THREAD) != link["group"]
            or str(link["group"]) != row["thread_id"]
            or type(section) is not int
            or section < 1
            or section > 128
            or section != field_value(config, M.SECTION)
            or section in successors
            or len(refs) != len(row["references"])
            or row["sender_ids"] != [field_value(config, f) for f in (M.SENDER_1, M.SENDER_2)]
            or any(type(config.get(f)) is not int or config[f] < 0 for f in _JUMPS)
            or set(refs) != {name for name, field in _FIELDS.items() if field_value(config, field)}
            or any(
                ref["status"] != "text"
                or not _text(ref, side)
                or ref["source_key"] != field_value(config, _FIELDS[role])
                for role, ref in refs.items()
            )
        ):
            return None
        previous = key
        base = {"config": key, "section": section}
        mode, jump, left, right = (config[k] for k in _JUMPS)
        if key == link.get("terminal"):
            # A message-less control record is a destination, never a line or
            # an instruction to start the visit. The two buttons converge here.
            if (
                row is not rows[-1]
                or mode != 3
                or jump
                or left
                or right
                or refs
                or section in sections
                or not sections
                or max(sections) >= section
                or successors.get(max(sections)) != [section, section]
                or not link.get("name")
                or _speaker(row, link, quest, side) != link["name"]
            ):
                return None
            sections[section].append({"terminal": True})
        elif mode == 0 and set(refs) == {"message"} and not left and not right:
            name = _speaker(row, link, quest, side, review=review)
            if not name or ("terminal" in link and name != link["name"]):
                return None
            ref = refs["message"]
            sections[section].append(
                {**base, "sender": name, "source_key": ref["source_key"], "text": _text(ref, side)}
            )
            if jump:
                successors[section] = [jump]
        elif (
            mode == 1 and not jump and row["sender_ids"] == [0, 0] and "option_1" in refs and "message" not in refs
        ):
            choices = []
            for n, dest in enumerate((left, right), 1):
                opt, reply = (refs.get(f"{role}_{n}") for role in ("option", "reply"))
                if bool(opt) != bool(dest) or reply and not opt:
                    return None
                if not dest:
                    continue
                data = {
                    **base,
                    "choice": n,
                    "next": dest,
                    "source_key": opt["source_key"],
                    "text": _text(opt, side),
                }
                if reply and opt["source_key"] != reply["source_key"]:
                    data.update(reply_key=reply["source_key"], reply=_text(reply, side))
                choices.append(data)
            sections[section].append({"options": choices})
            successors[section] = [c["next"] for c in choices]
        else:
            return None
    # Every inter-section transition must be explicit. A larger section
    # number or config ID is not evidence of a successor.
    last = max(sections)
    if (
        successors.get(last) == [last + 1, last + 1]
        and "options" in sections[last][-1]
        and rows[-1]["section"] == last
    ):
        # Preserve both final choices, with an explicit open end. Never
        # treat an absent destination as an actual response or a successful exit.
        for answer in sections[last][-1]["options"]:
            answer["unbound"] = True
        del successors[last]
    if review:
        # A pair of explicit final replies can point to the same absent section.
        # Keep both real replies and show the break instead of inventing a join.
        tails = [k for k, ds in successors.items() if ds == [last + 1]]
        if len(tails) == 2 and any(set(ds) == set(tails) for ds in successors.values()):
            for k in tails:
                if "options" not in sections[k][-1]:
                    sections[k][-1]["open_to"] = last + 1
                    del successors[k]
    if 1 not in sections or any(k >= dest or dest not in sections for k, ds in successors.items() for dest in ds):
        return None
    return sections, successors


def _walk(sections, successors):
    post = {}
    for key in sorted(sections, reverse=True):
        children = successors.get(key)
        shared = set.intersection(*(post[c] for c in children)) if children else set()
        post[key] = {key, *shared}
    result = []
    visited = set()

    def emit(key, stop, depth):
        while key != stop:
            if key in visited or not key:
                return False
            visited.add(key)
            children = successors.get(key, [])
            for record in sections[key]:
                if choices := record.get("options"):
                    join = min(post[key] - {key}, default=None)
                    for choice in choices:
                        result.append({**choice, "depth": depth})
                        if not choice.get("unbound") and not emit(choice["next"], join, depth + 1):
                            return False
                    key = join
                elif "terminal" not in record:
                    result.append({**record, "depth": depth})
            if "options" not in record:
                key = children[0] if children else None
        return True

    if not emit(1, None, 0):
        return [], set()
    return result, visited


def read_letter(rows, link, quest, side):
    """Expand either response through its first guaranteed reunion, then resume once."""
    if not (script := _sections(rows, link, quest, side)):
        return []
    result, visited = _walk(*script)
    return result if visited == script[0].keys() else []


def review_letter(rows, link, side, *, quest=None):
    """For manual reading only. Preserve an unlinked duplicate outside the conversation."""
    if not (script := _sections(rows, link, quest or {}, side, review=True)):
        return None
    sections, successors = script
    route, visited = _walk(sections, successors)
    if not route:
        return None
    other = sections.keys() - visited
    detached = []
    if other:
        last = max(sections)
        if other != {last} or len(sections[last]) != 1 or last in successors:
            return None
        row = sections[last][0]
        if (
            "sender" not in row
            or "open_to" in row
            or not any(
                v.get("sender") == row["sender"]
                and v["text"] == row["text"]
                and v["section"] not in successors
                and "open_to" not in v
                for v in route
            )
        ):
            return None
        detached.append(row)
    return {"route": route, "detached": detached}


def step_letters(step):
    yield from step.get("city_letters", ())
    if invite := step.get("partner_invite"):
        yield invite


def read_letters(reader, steps, quests):
    requested = {(key, link["group"]): link for key, step in steps.items() for link in step_letters(step)}
    if not requested or not reader.has_member(MESSAGES):
        return {}
    groups = defaultdict(list)
    ids = {str(n): n for _, n in requested}
    for row in reader.rows(MESSAGES):
        if (group := ids.get(row.get("thread_id"))) is not None:
            groups[group].append(row)
    result = {}
    for (key, group), link in requested.items():
        if key not in quests:
            continue
        routes = {s: read_letter(groups[group], link, quests[key], s) for s in ("M", "F")}
        if all(routes.values()):
            result[key, group] = routes
    return result


def audit_invitations(reader, steps, quests):
    """Check both readings against the separate message audit, without copying any text."""
    starts = {k: s for k, s in steps.items() if "partner_invite" in s}
    if not starts:
        return {}
    routes = read_letters(reader, starts, quests)
    result = {}
    for key, step in starts.items():
        invite = step["partner_invite"]
        group = invite["group"]
        pair = routes.get((key, group))
        if not pair:
            raise ValueError(f"邀约私信分支或署名与消息审计不符 {key} / {group}")
        visit = steps[invite["meeting"]]["partner_visit"]
        result[str(key)] = {
            "group": group,
            "meeting": invite["meeting"],
            "parent": visit["parent"],
            "memory": visit["memory"]["media"],
            "routes": {
                s: {"messages": sum("sender" in r for r in rows), "choices": sum("choice" in r for r in rows)}
                for s, rows in pair.items()
            },
        }
    return result


def _literal(value: str) -> str:
    """Preserve censored words and inline symbols as printed game text."""
    value = value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    for char in ("\\", "*", "`", "[", "]"):
        value = value.replace(char, "\\" + char)
    return value


def letter_text(rows: list[dict], *, detail: bool = False) -> list[str]:
    result = []
    for row in rows:
        indent = "> " * row["depth"]
        label = f"可选回复 {row['choice']}" if "choice" in row else _literal(row["sender"])
        key_ref = f"`{row['config']}` " if detail else ""
        result.extend(
            [
                indent + key_ref + f"**{label}**　" + _literal(row["text"]).replace("\n", "\n" + indent),
                "",
            ]
        )
        if row.get("reply") and row["reply"] != row["text"]:
            result.extend(
                [
                    indent + "> **发送内容**　" + _literal(row["reply"]).replace("\n", "\n" + indent + "> "),
                    "",
                ]
            )
    if rows[-1].get("unbound"):
        result.extend(["*两项回复都指向未收录的消息段，后续待核实。*", ""])
    return result
