"""Compare reused task keys without merging tasks or creating dependencies."""

from __future__ import annotations

from collections import defaultdict
from itertools import combinations

from .city_tracking import quest_name
from .city_travel import _adjacent
from .tracks import threshold

_TEXT_KEYS = ("name_key", "description_key", "target_key")
_NOTES = {
    "boundary": "两端共用原文，一项在段末，一项在段首。没有直接连接。",
    "same_text": "两项共用原文，各有任务连接或进度条件。",
    "other_parent": "原文相同，所属任务不同。",
    "label_only": "主城标签键相同，任务原文键不同。",
    "text_only": "任务原文键相同，主城标签键不同。",
}


def linear_objectives(index, members):
    if any(type(index.steps[k].get("offset")) is not int for k in members):
        return []
    track = sorted(members, key=lambda k: index.steps[k]["offset"])
    if len({index.steps[k]["parent"] for k in track}) != 1:
        return []
    for pos, key in enumerate(track):
        step = index.steps[key]
        path = step.get("city_path", {})
        if (
            step["offset"] != pos
            or step.get("open_start") != (pos == 0)
            or step.get("open_end") != (pos == len(track) - 1)
            or step["chain"] != track[0]
            or step["subquests"]
            or path.get("previous") != track[max(0, pos - 1) : pos]
            or path.get("next") != track[pos + 1 : pos + 2]
        ):
            return []
    return track


def _same_edges(step, row, key):
    path = step.get("city_path", {})
    return (step.get("id") == row.get("id") == key and row.get("kind") == 5
            and all(path.get(edge) == row.get(edge) and isinstance(row.get(edge), list)
                    for edge in ("previous", "next")))


def matches_objective(index, quests, key, *, legacy=False):
    """Check task identity and both graph edges. Old objectives can share a text key."""
    step, row = index.steps[key], quests.get(key, {})
    name = quest_name(quests, step.get("parent"))
    if not name or name != step.get("parent_name") or not _same_edges(step, row, key):
        return False
    target, label = row.get("target_key", ""), step["city_path"].get("label_key")
    if legacy and isinstance(target, str) and target.startswith("QuestTarget_"):
        suffix = target.removeprefix("QuestTarget_")
        return suffix.isdecimal() and label in (target, f"MainCityQuestDescText_{suffix}")
    return target == label == f"QuestTarget_{key}"


def adjacent_goals(index, quests, key, *, legacy=False):
    steps = index.steps
    prev = steps[key]["city_path"]["previous"]
    before = prev[0] if len(prev) == 1 and prev[0] in steps and _adjacent(steps, prev[0]) == key else None
    return [k for k in (before, key, _adjacent(steps, key))
            if k and matches_objective(index, quests, k, legacy=legacy) and quests[k].get("target")]


def _junction(view, pivot, edge, back, label):
    """Cross-check every branch against QuestConfig. A missing parent stays unassigned."""
    steps, quests = view.index.steps, view.quests
    root = steps[pivot]
    peers = root["city_path"][edge]
    if (len(peers) < 2 or len(peers) != len(set(peers)) or pivot in peers
            or not matches_objective(view.index, quests, pivot, legacy=True) or not quests[pivot].get("target")):
        return ""
    names = []
    for k in peers:
        step, row = steps.get(k, {}), quests.get(k, {})
        if (not _same_edges(step, row, k) or not row.get("target") or row[back] != [pivot]
                or step.get("parent") not in (None, root["parent"])):
            return ""
        note = ""
        if not step.get("parent"):
            if row[edge] or step.get("resource_groups"):
                return ""
            note = "（父任务未标明）"
        elif (root.get("resource_groups") != step.get("resource_groups")
              or root.get("parent_name") != step.get("parent_name")):
            return ""
        elif not matches_objective(view.index, quests, k, legacy=True):
            note = "（按任务目标文字，主城标签不同）"
        names.append(f"“{view.resume_label(k)}”{note}")
    return f"> “{view.resume_label(pivot)}”列有多个{label}目标　{'、'.join(names)}。未确定这些目标之间的先后。"


def objective_context(view, key):
    """Keep joins and splits outside the local chain. Do not infer an AND/OR from a list of edges."""
    index, quests = view.index, view.quests
    step = index.steps[key]
    season = index.diagnostics.get("season_one", {})
    parents = season.get("entries", ()) if season.get("status") == "checked" else ()
    if not parents or not _same_edges(step, quests.get(key, {}), key) or not quests[key].get("target"):
        return []
    result = []
    if step.get("parent") in parents and matches_objective(index, quests, key, legacy=True):
        window = adjacent_goals(index, quests, key, legacy=True)
        if len(window) > 1:
            path = " → ".join(f"**{view.resume_label(k)}**" if k == key else view.resume_label(k) for k in window)
            result.extend([f"> 任务目标　{path}", ""])
    for direction, back, label in (("previous", "next", "前置"), ("next", "previous", "后续")):
        for pivot in (key, *step["city_path"][back]):
            row = index.steps.get(pivot, {})
            if row.get("parent") in parents and (pivot == key or key in row.get("city_path", {}).get(direction, ())):
                if note := _junction(view, pivot, direction, back, label):
                    result.extend([note, ""])
    return result


def _cut(a, b):
    x, y = a["city_path"], b["city_path"]
    return (
        a.get("chain") != b.get("chain")
        and a.get("open_end")
        and not a.get("open_start")
        and b.get("open_start")
        and not b.get("open_end")
        and x.get("previous")
        and x.get("next") == []
        and y.get("previous") == []
        and y.get("next")
    )


def related_goals(steps, quests, keys, *, focus=None):
    """Match original localization keys, not display text or numbering."""
    labels, texts = defaultdict(list), defaultdict(list)
    signatures = {}
    for key in keys:
        step = steps.get(key, {})
        info = quests.get(key, {})
        title = step.get("city_path", {}).get("label_key")
        signature = tuple(info.get(k) for k in _TEXT_KEYS)
        if not title or not step.get("parent") or not all(signature):
            continue
        signatures[key] = (title, signature)
        labels[title].append(key)
        texts[signature].append(key)
    result = defaultdict(list)
    pairs = set()
    for items in (labels, texts):
        for peers in items.values():
            if len(peers) < 2 or (focus is not None and focus not in peers):
                continue
            pairs.update(combinations(sorted(set(peers)), 2))
    for left, right in sorted(pairs):
        if focus is not None and focus not in (left, right):
            continue
        a, b = steps[left], steps[right]
        lkey, source = signatures[left]
        rkey, other = signatures[right]
        if lkey != rkey:
            kind = "text_only"
        elif source != other:
            kind = "label_only"
        elif a["parent"] != b["parent"]:
            kind = "other_parent"
        elif _cut(a, b) or _cut(b, a):
            kind = "boundary"
        else:
            kind = "same_text"
        edge = {"relation": kind, "anchor": f"goal-{left}-{right}"}
        if source == other:
            edge.update(zip(_TEXT_KEYS, source))
        if lkey == rkey:
            edge["label_key"] = lkey
        if kind == "boundary":
            edge["end"], edge["start"] = (left, right) if a["open_end"] else (right, left)
        result[left].append({**edge, "peer": right})
        result[right].append({**edge, "peer": left})
    return dict(result)


def goal_note(edge):
    return _NOTES[edge["relation"]]


def window_comparison(index, quests, key):
    """Locate a text overlap with two adjacent objectives, independently of the live quest window."""
    step = index.steps.get(key, {})
    source = quests.get(key, {})
    if not step.get("city_window") or not all(source.get(k) for k in ("name", "description", "target")):
        return None
    if source["description"] == source["target"]:
        return None
    pairs = []
    for finish, second in index.steps.items():
        b = quests.get(finish, {})
        if (
            not second.get("parent")
            or second["parent"] == step["parent"]
            or b.get("name") != source["name"]
            or b.get("description") != source["target"]
        ):
            continue
        previous = second.get("city_path", {}).get("previous", ())
        if len(previous) != 1 or previous[0] not in index.steps:
            continue
        start = previous[0]
        first = index.steps[start]
        a = quests.get(start, {})
        if (
            a.get("name") == source["name"]
            and a.get("target") == source["description"]
            and first.get("parent") == second["parent"]
            and first["chain"] == second["chain"]
            and first["offset"] + 1 == second["offset"]
            and first.get("city_path", {}).get("next") == [finish]
        ):
            pairs.append((start, finish))
    if len(pairs) != 1:
        return None
    start, finish = pairs[0]
    episodes = [
        k for k in index.episodes if k in index.steps and threshold(index.steps[k]["completion"]) == finish
    ]
    if len(episodes) != 1:
        return None
    episode = episodes[0]
    return {
        "relation": "text_overlap",
        "steps": [start, finish],
        "episode": episode,
        "condition": index.steps[episode]["completion"]["terms"][0]["id"],
    }


def overlap_note(view, key):
    info = window_comparison(view.index, view.quests, key)
    if not info:
        return []
    episode = info["episode"]
    first, last = info["steps"]
    name = view.index.episodes[episode]["name"]
    if view.anchors:
        interval = view.unlocks.get(episode, {})
        if interval.get("to") != last or first not in interval.get("steps", ()):
            return []
        name = f"[《{name}》](#episode-{episode})"
    else:
        name = f"《{name}》"
    body = [
        f"**相似任务对照**　这条记录的说明和目标分别与“{view.resume_label(first)}”的目标、"
        f"“{view.resume_label(last)}”的说明相同。回放{name}检查后一步的完成状态。"
        "文字重合不能证明演出重复播放。",
        "",
    ]
    if view.detail:
        body.extend([f"`{episode}` 的解锁条件 `{info['condition']}` 检查 `{last}` 状态 3。", ""])
    return body


def attach_goals(index, quests, tasks):
    pairs = related_goals(index.steps, quests, [row["step"] for row in tasks])
    for row in tasks:
        if row["step"] in pairs:
            row["related_goals"] = pairs[row["step"]]


def goal_context(view, key):
    if not view.index.steps[key].get("city_path"):
        return []
    items = related_goals(view.index.steps, view.quests, view.index.steps, focus=key).get(key, [])
    if not items:
        return []
    result = ["## 共用文字的其他任务", "", "以下用于区分入口。每项的进度要求、关联对白和奖励分别核对。", ""]
    for item in items:
        peer = item["peer"]
        label = view.title(peer)
        step = view.index.steps[peer]
        name = quest_name(view.quests, step.get("parent"))
        owner = f"《{name}》 · " if name and name == step.get("parent_name") else ""
        result.extend([f"- {owner}**{label}**　`{peer}`　{goal_note(item)}", ""])
        if view.detail:
            result.extend(["  " + " · ".join(f"`{item[k]}`" for k in ("label_key", *_TEXT_KEYS) if k in item), ""])
    return result
