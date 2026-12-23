"""Season-one progress read by ambient events. Neither the payload nor a list position is a call."""

from __future__ import annotations

import re
from collections import defaultdict

from ..playback.relations import condition
from .legacy_tables import _table

TIME_TABLES = {"TimeEvent", "TimeRandom", "TimeEventGroup", "Achievement", "InteractData"}


def _positive(n):
    return type(n) is int and n > 0


def _interaction(checks):
    if [c["slot"] for c in checks] != [2, 10]:
        return None
    rule = checks[1]["rule"]
    if rule["logic"] == "single" and rule["terms"][0].get("kind") == 3024:
        if m := re.fullmatch(r"InteractID:([1-9]\d*)", rule["terms"][0]["arguments"]):
            return int(m[1])


def time_events(tables, data, members, text):
    groups = _table(data, "TimeEventGroup")
    pools = defaultdict(list)
    for pool, row in _table(data, "TimeRandom").items():
        group = row.number(1)
        if group not in groups:
            continue
        for slot in (15, 16):
            for key in dict.fromkeys(row.numbers(slot)):
                pools[key].append(dict(pool=pool, group=group, slot=slot))

    # The text-only Achievement export omits slot 12. A matching interaction
    # without exactly the same prerequisite could belong to a different event.
    achievements = defaultdict(list)
    for key, row in _table(data, "Achievement").items():
        achievements[row.text(12), row.text(5)].append((key, row.text(1), row.text(2)))
    actions = _table(data, "InteractData")
    events = []
    for key, row in _table(data, "TimeEvent").items():
        checks = [dict(slot=s, rule=condition(expr, tables)) for s in (2, 10) if (expr := row.text(s))]
        terms = [t for c in checks for t in c["rule"]["terms"]]
        if (not any(t.get("quest") in members for t in terms) or any("kind" not in t for t in terms)
                or any(c["rule"]["logic"] == "unknown" for c in checks)):
            continue
        item = dict(id=key, value=row.number(4), checks=checks, pools=pools[key])
        unassigned = {t["quest"] for t in terms if t.get("quest") in tables.city_labels
                      and t["quest"] not in tables.parents and t["quest"] not in tables.subquests
                      and tables.city_labels[t["quest"]] == f"MainCityQuestDescText_{t['quest']}"}
        if unassigned:
            item["unassigned"] = sorted(unassigned)
        match = achievements[row.text(2), row.text(10)]
        if len(match) == 1 and (action := _interaction(checks)) in actions:
            achievement, title_key, body_key = match[0]
            title, body = text.get(title_key), text.get(body_key)
            if (title_key == f"AchievementName_{achievement}" and body_key == f"AchievementDes_{achievement}"
                    and title and body):
                item["achievement"] = dict(id=achievement, action=action, title=title, body=body,
                                           requirement=row.text(2), completion=row.text(10))
        events.append(item)
    return events


def check_time_events(index, members, events, tables):
    seen, groups = set(), {}
    for item in events:
        key, checks = item["id"], item["checks"]
        slots = [c["slot"] for c in checks]
        quests = {t["quest"] for c in checks for t in c["rule"]["terms"] if "quest" in t}
        if (not _positive(key) or key in seen or not _positive(item["value"]) or not quests & members
                or slots not in ([2], [10], [2, 10]) or not all(map(_positive, slots))
                or any(c["rule"]["logic"] == "unknown" or condition(c["rule"]["expression"], tables) != c["rule"]
                       or any("kind" not in t for t in c["rule"]["terms"]) for c in checks)):
            raise ValueError("时间事件的条件与任务不符")
        seen.add(key)
        unassigned = item.get("unassigned", [])
        if (sorted(set(unassigned)) != unassigned
                or any(not _positive(k) or k not in quests or k in index.steps for k in unassigned)):
            raise ValueError("时间事件的无归属目标不符")
        registrations = set()
        for ref in item["pools"]:
            pool, group, slot = ref["pool"], ref["group"], ref["slot"]
            if (not _positive(pool) or not _positive(group) or not _positive(slot) or slot not in (15, 16)
                    or groups.setdefault(pool, group) != group or (pool, slot) in registrations):
                raise ValueError("时间事件的分组不符")
            registrations.add((pool, slot))
        if "achievement" in item:
            a = item["achievement"]
            if (not _positive(a["id"]) or not _positive(a["action"]) or _interaction(checks) != a["action"]
                    or any(not isinstance(a[k], str) or not a[k].strip() for k in ("title", "body"))
                    or [a["requirement"], a["completion"]] != [c["rule"]["expression"] for c in checks]):
                raise ValueError("时间事件与成就的两组条件不符")
