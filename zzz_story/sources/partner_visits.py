"""Bind a message invitation and a partner memory via independent quest gates.

The memory unlocks after the last visit step. It is not an instruction to play
that memory inside the step, or proof of a particular live conversation.
"""

from __future__ import annotations

import re
import struct
from collections import defaultdict

from ..clean import catalog_text
from .city_progress import _state, message_scripts, thread_digest
from .legacy_tables import _table

_TABLES = {
    "MessageConfig",
    "MessageGroupConfig",
    "MessageNPC",
    "PartnerConfig",
    "PartnerEventConfig",
    "PartnerMemoryConfig",
    "NPCSub",
    "MainCityObject",
    "Perform",
    "ConditionConfig",
}


def _single(step, state):
    rule = step.get("completion", {})
    if rule.get("logic") != "single" or len(rule.get("terms", ())) != 1:
        return None
    term = rule["terms"][0]
    quest = term.get("quest")
    if (
        term.get("kind") == 3014
        and type(quest) is int
        and quest > 0
        and type(term.get("state")) is int
        and term["state"] == state
        and term.get("arguments") == f"ID:{quest}|State:{state}"
        and type(term.get("id")) is int
        and term["id"] > 0
        and rule.get("expression") == str(term["id"])
    ):
        return quest
    return None


def _pairs(steps):
    """The invite must check the start of exactly the chain required by the next step."""
    children = defaultdict(set)
    for key, s in steps.items():
        if s.get("parent"):
            children[s["parent"]].add(key)
    for key, step in steps.items():
        first = _single(step, 1)
        next_steps = step.get("city_path", {}).get("next", ())
        if (
            first not in steps
            or not step.get("parent")
            or not step.get("chain")
            or type(step.get("offset")) is not int
            or len(next_steps) != 1
        ):
            continue
        meet = next_steps[0]
        following = steps.get(meet, {})
        parent = _single(following, 3)
        if (
            not parent
            or following.get("parent") != step["parent"]
            or step["parent"] == parent
            or following.get("city_path", {}).get("previous") != [key]
            or following.get("chain") != step.get("chain")
            or following.get("offset") != step["offset"] + 1
            or first not in children[parent]
            or len(children[parent]) < 2
            or any(type(steps[k].get("offset")) is not int for k in children[parent])
        ):
            continue
        route = sorted(children[parent], key=lambda k: steps[k]["offset"])
        if route[0] != first:
            continue
        if all(
            steps[k].get("chain") == first
            and steps[k]["offset"] == i
            and steps[k].get("open_start") is (i == 0)
            and steps[k].get("open_end") is (i == len(route) - 1)
            and steps[k].get("city_path", {}).get("previous") == route[max(i - 1, 0) : i]
            and steps[k].get("city_path", {}).get("next") == route[i + 1 : i + 2]
            and len(steps[k].get("city_targets", ())) == 1
            for i, k in enumerate(route)
        ):
            yield key, meet, parent, route


def _closed_invitation(records, contact):
    """Both final replies must reach the same empty control row, with one named sender."""
    if len(records) < 3:
        return False
    last = records[-1]
    if (
        last[1:3] != [contact, contact]
        or last[4] != 3
        or any(last[5:])
        or records[-2][4] != 1
        or records[-2][6:8] != [last[3], last[3]]
        or not any(v[4] == 0 for v in records[:-1])
    ):
        return False
    for row in records[:-1]:
        if not 0 < row[3] < last[3]:
            return False
        if row[4] == 0:
            if row[1:3] != [contact, contact] or not row[8] or any(row[6:8]) or any(row[9:]):
                return False
        elif row[4] == 1:
            if any(row[1:3]) or row[5] or row[8] or not row[9] or not row[6] or bool(row[7]) != bool(row[11]):
                return False
        else:
            return False
    return True


def _visits(steps, data, tables, text, pairs):
    events = _table(data, "PartnerEventConfig")
    partners = _table(data, "PartnerConfig")
    objects = _table(data, "MainCityObject")
    npcs = _table(data, "NPCSub")
    contacts = _table(data, "MessageNPC")
    links = defaultdict(list)
    for group, row in _table(data, "MessageGroupConfig").items():
        missions = row.numbers(22)
        if len(missions) == 1 and missions == row.numbers(23) and row.number(9) == 0 and row.number(7) > 0:
            links[missions[0]].append((group, row.number(7)))
    wanted = {group for _, _, parent, _ in pairs for group, _ in links[parent]}
    scripts = message_scripts(data, wanted)
    memories = defaultdict(list)
    for key, row in _table(data, "PartnerMemoryConfig").items():
        gate = _state(row.text(5), tables.conditions)
        if not gate or gate["kind"] != 3014 or gate["state"] != 3:
            continue
        token = row.number(4)
        perf = tables.perform.get(token)
        if not perf or perf.kind != 1 or not perf.wise or not perf.belle or not perf.title_key:
            continue
        title = catalog_text(text.get(row.text(1)))
        if title and title == catalog_text(text.get(perf.title_key)):
            memories[row.number(2), gate["step"]].append(
                dict(
                    id=key,
                    name_key=row.text(1),
                    title=title,
                    condition=gate,
                    media=f"perform:{token}",
                    title_key=perf.title_key,
                )
            )
    for start, meet, parent, route in pairs:
        if len(links[parent]) != 1 or parent not in events or route[0] not in events:
            continue
        group, contact = links[parent][0]
        agent = events[parent].number(2)
        matches = memories[agent, route[-1]]
        if (
            events[route[0]].number(2) != agent
            or agent not in partners
            or len(matches) != 1
            or contact not in contacts
        ):
            continue
        profile = partners[agent]
        npc = profile.number(4)
        tags = [steps[k]["city_targets"][0] for k in route]
        if npc not in npcs or any(t not in objects or objects[t].number(1) != npc for t in tags):
            continue
        keys = [contacts[contact].text(2), npcs[npc].text(1), profile.text(15)]
        name = text.get(keys[0])
        if (
            not name
            or not name.strip()
            or not all(k and text.get(k) == name for k in keys)
            or any((alias := objects[t].text(4)) and text.get(alias) != name for t in tags)
        ):
            continue
        records = scripts[group]
        # Mode 3 is a control row with no body. Render only the preceding
        # choice and message records, never synthesize a reply or an action.
        if not _closed_invitation(records, contact):
            continue
        invite = dict(
            group=group,
            contact=contact,
            script_sha256=thread_digest(records),
            terminal=records[-1][0],
            meeting=meet,
            name=name,
        )
        visit = dict(
            invitation=start,
            partner=agent,
            name=name,
            npc=npc,
            name_keys=keys,
            parent=parent,
            steps=route,
            objects=tags,
            memory=matches[0],
        )
        yield start, invite, meet, visit


def connect_visits(steps, data, tables, text, diagnostics):
    if not _TABLES <= data.tables.keys() or not (pairs := list(_pairs(steps))):
        return
    try:
        visits = list(_visits(steps, data, tables, text, pairs))
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, struct.error) as exc:
        diagnostics["partner_visits"] = {"status": "unavailable", "reason": type(exc).__name__}
        return
    if visits:
        for key, invite, meeting, visit in visits:
            steps[key]["partner_invite"] = invite
            steps[meeting]["partner_visit"] = visit
        diagnostics["partner_visits"] = {"pairs": len(visits)}


def memory_tokens(steps):
    return {s["partner_visit"]["memory"]["media"] for s in steps if "partner_visit" in s}


def check_visits(index):
    linked = {k: s["partner_visit"] for k, s in index.steps.items() if "partner_visit" in s}
    offers = {k: s["partner_invite"] for k, s in index.steps.items() if "partner_invite" in s}
    count = index.diagnostics.get("partner_visits", {}).get("pairs", 0)
    if type(count) is not int or count != len(linked) or count != len(offers):
        raise ValueError("邀约任务数量不符")
    if not count:
        return
    sources = index.diagnostics.get("data", {}).get("tables", {})
    for table in _TABLES:
        source = sources.get(table, {})
        if (
            not source.get("block")
            or not source.get("cab")
            or not re.fullmatch("[0-9a-f]{64}", source.get("sha256", ""))
        ):
            raise ValueError("邀约缺少配置来源")
    pairs = {b: (a, p, r) for a, b, p, r in _pairs(index.steps)}
    groups = {}
    histories = {}
    invitations = {}
    for key, visit in linked.items():
        start = visit["invitation"]
        if (start, visit["parent"], visit["steps"]) != pairs.get(key) or start not in offers:
            raise ValueError("邀约与会面任务链不符")
        invite = offers[start]
        memory = visit["memory"]
        gate = memory["condition"]
        item = index.media.get(memory["media"], {})
        if (
            invite["meeting"] != key
            or invite["name"] != visit["name"]
            or not visit["name"].strip()
            or any(
                type(n) is not int or n <= 0
                for n in (
                    invite["group"],
                    invite["contact"],
                    invite["terminal"],
                    visit["partner"],
                    visit["npc"],
                    memory["id"],
                    gate["id"],
                    *visit["objects"],
                )
            )
            or not re.fullmatch("[a-f0-9]{64}", invite["script_sha256"])
            or visit["objects"] != [index.steps[k]["city_targets"][0] for k in visit["steps"]]
            or len(visit["name_keys"]) != 3
            or not all(isinstance(k, str) and k.strip() for k in visit["name_keys"])
            or gate != {"kind": 3014, "step": visit["steps"][-1], "id": gate["id"], "state": 3}
            or not re.fullmatch(r"perform:[1-9]\d*", memory["media"])
            or item.get("kind") != "GalGame"
            or not all(item.get("assets", {}).get(side) for side in ("F", "M"))
            or not memory["title"]
            or memory["title"] != item.get("title")
            or not memory["title_key"]
            or item.get("title_key") != memory["title_key"]
            or not memory["name_key"]
        ):
            raise ValueError("邀约私信、角色或回忆条件不符")
        # Distinct story branches can point at the same visit. Their anchors
        # stay local, while the underlying message and memory must agree.
        letter = {k: v for k, v in invite.items() if k != "meeting"}
        record = {k: v for k, v in visit.items() if k != "invitation"}
        if (
            groups.setdefault(invite["group"], (visit["parent"], letter)) != (visit["parent"], letter)
            or invitations.setdefault(visit["parent"], letter) != letter
            or histories.setdefault(visit["parent"], record) != record
        ):
            raise ValueError("共用邀约配置不一致")
