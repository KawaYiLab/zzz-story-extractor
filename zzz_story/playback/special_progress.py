"""Compare replay requirements with their objective chains, separately from calls.

A continue-story condition constrains completion. It cannot prove when the
referenced task starts, or turn optional objectives into mandatory events.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from ..sources.season_tasks import _state
from .archive import tape_groups
from .audit import replay_calls
from .city_goals import adjacent_goals, linear_objectives, matches_objective
from .city_resume import step_keys
from .city_tracking import quest_name
from .tracks import threshold


@dataclass(frozen=True, slots=True)
class ParentGate:
    parent: int
    steps: tuple[int, ...]
    episodes: tuple[int, ...]


def _same_episode(index, quests, eid, parent, tape):
    ep, row, step = index.episodes[eid], quests.get(eid, {}), index.steps[eid]
    return (
        ep.get("tape") == tape and ep.get("tape_id") == tape["id"]
        and row.get("id") == eid and row.get("kind") == 1 and row.get("name_key") == f"QuestName_{eid}"
        and ep.get("name_key") in (row["name_key"], quests[parent]["name_key"])
        and not step.get("parent") and not step.get("subquests")
    )


def parent_gates(index, quests) -> dict[int, ParentGate]:
    """A whole-quest gate is never a call from the last objective."""
    candidates = defaultdict(list)
    for eid in index.episodes:
        step = index.steps.get(eid, {})
        rule = step.get("activation", {})
        if rule != step.get("completion") or not (test := _state(rule, 3)):
            continue
        parent, condition = test
        if parent in index.steps or not quest_name(quests, parent) or type(condition) is not int or condition <= 0:
            continue
        candidates[parent].append(eid)
    if not candidates:
        return {}
    members = defaultdict(list)
    children = set()
    for key, step in index.steps.items():
        if (parent := step.get("parent")) in candidates:
            members[parent].append(key)
        children.update(c["id"] for c in step.get("subquests", ()))
    result = {}
    for parent, episodes in candidates.items():
        tape = index.episodes[episodes[0]].get("tape") or {}
        groups = tape.get("resource_groups", ())
        if (len(groups) != 1 or type(groups[0]) is not int or groups[0] <= 0
                or type(tape.get("id")) is not int or tape["id"] <= 0):
            continue
        if not children.isdisjoint(members[parent]) or not children.isdisjoint(episodes):
            continue
        if not all(_same_episode(index, quests, e, parent, tape) for e in episodes):
            continue
        track = linear_objectives(index, members[parent])
        if not track or any(index.steps[k].get("resource_groups") != groups
                            or not matches_objective(index, quests, k) for k in track):
            continue
        result[parent] = ParentGate(parent, tuple(track), tuple(episodes))
    return result


def _objective(view, key):
    row = view.quests[key]
    name = view.title(key) if row.get("target") or row.get("name") else "无目标文字"
    return name + (f" `{key}`" if view.detail else "")


def task_window(view, link: ParentGate, focus: int | None = None):
    """Use step ordinals even for repeated objectives and unnamed transitions."""
    steps = link.steps
    positions = range(len(steps))
    if focus is not None:
        pos = steps.index(focus)
        positions = range(max(pos - 1, 0), min(pos + 2, len(steps)))
    elif len(steps) > 4:
        positions = (0, len(steps) - 1)
    labels = []
    for pos in positions:
        key = steps[pos]
        label = f"{pos + 1}. {_objective(view, key)}"
        labels.append(f"**{label}**" if key == focus else label)
    return (" … " if len(steps) > 4 and focus is None else " → ").join(labels)


def parent_note(view, link: ParentGate, *, focus=None, brief=False):
    label = f"《{quest_name(view.quests, link.parent)}》" + (f" `{link.parent}`" if view.detail else "")
    if focus is None:
        text = f"完成{label}后满足本节的回放条件。"
        if len(link.episodes) > 1:
            text += f"{len(link.episodes)} 节回放共用这一条件。"
    else:
        names = []
        for pos, eid in enumerate(link.episodes, 1):
            ep = view.index.episodes[eid]
            name = ep.get("name") or f"未命名回放（同组第 {pos} 节）"
            names.append(f"《{name}》" + (f" `{eid}`" if view.detail else ""))
        text = f"完成整项{label}后满足{'、'.join(names)}的回放条件。"
    if brief:
        return [f"> {text}", ""]
    return [f"> {text}解锁条件不能确定演出发生在哪一步。", ">",
            f"> 任务进度（共 {len(link.steps)} 步）　{task_window(view, link, focus)}", ""]


def parent_page(view, link: ParentGate):
    result = ["## 任务目标", ""]
    for pos, key in enumerate(link.steps, 1):
        result.append(f"{pos}. {_objective(view, key)}")
    result.extend(["", "## 完成整项任务后解锁的回放", "",
                   "以下按回放目录分节。解锁条件不能确定演出发生在哪一步。", ""])
    for eid in link.episodes:
        result.extend(view.episode(eid, parent_view=True))
    return result


def call_note(view, token, *, neighbors=False):
    """Only cite the caller's own task. It can precede the unlock task by several chapters."""
    if not (view.context or view.detail) or view.story_reading or view.anchors:
        return ""
    if view.callers is None:
        view.callers = replay_calls(view.index)
    if not (hit := view.callers.get(token)):
        return ""
    key = hit.step
    steps = view.index.steps
    step = steps[key]
    if not matches_objective(view.index, view.quests, key) or not view.quests[key].get("target"):
        return ""
    link = view.parent_link(step["parent"])
    text = _objective(view, key)
    if link:
        text = task_window(view, link, key) if neighbors else f"第 {link.steps.index(key) + 1} 步 · {text}"
    elif neighbors:
        text = " → ".join(f"**{text}**" if k == key else _objective(view, k)
                          for k in adjacent_goals(view.index, view.quests, key))
    if view.detail:
        text += f"　`{hit.callback}` → 条件 `{hit.condition}`（{hit.paths} 条路径）"
    return f"任务脚本《{step['parent_name']}》　{text}"


def _markers(index, episodes, track):
    """Several episodes can require exactly the same step. Keep all of them."""
    markers = defaultdict(list)
    last = -1
    for eid in episodes:
        if eid not in index.steps:
            continue
        rule = index.steps[eid]["completion"]
        step = threshold(rule)
        if step not in track or rule["terms"][0].get("kind") != 3014:
            continue
        pos = track.index(step)
        if pos < last:
            return {}
        markers[pos].append(eid)
        last = pos
    return dict(markers)


def progress(index, tape_id):
    episodes = tape_groups(index).get(tape_id, ())
    if not episodes:
        return {}
    tape = index.episodes[episodes[0]]["tape"]
    groups = tape.get("resource_groups", ())
    if not tape.get("name_key", "").endswith("_ova") or len(groups) != 1:
        return {}
    chains = defaultdict(list)
    returns = defaultdict(list)
    for key, step in index.steps.items():
        if not step.get("parent") or step.get("resource_groups") != groups:
            continue
        chains[step["chain"]].append(key)
        if info := step.get("city_resume"):
            for target in step_keys(step):
                returns[target].append(
                    {"step": key, "scope": info["scope"], "target": info["target"], "next": info["next"]}
                )
    result = {}
    for members in chains.values():
        track = linear_objectives(index, members)
        marks = _markers(index, episodes, track)
        for pos, key in enumerate(track):
            data = {}
            if pos in marks:
                data["at"] = marks[pos]
            else:
                earlier = [i for i in marks if i < pos]
                later = [i for i in marks if i > pos]
                if earlier:
                    data["after"] = marks[max(earlier)]
                if later:
                    data["before"] = marks[min(later)]
            if len(returns[key]) == 1:
                data["resume"] = returns[key][0]
            if data:
                result[key] = data
    return result


def reference(index, point, *, links=False, detail=False):
    def episode(eid):
        name = index.episodes[eid].get("name") or "未命名回放"
        label = f"《{name}》"
        if links:
            return f"[{label}](#episode-{eid})"
        return label + (f" `{eid}`" if detail else "")

    def names(field):
        return "、".join(episode(e) for e in point[field])

    if "at" in point:
        return f"本步也是{names('at')}的解锁目标"
    if "before" in point and "after" in point:
        return f"本步在{names('after')}与{names('before')}的解锁目标之间"
    if "before" in point:
        return f"本步在{names('before')}的解锁目标之前"
    if "after" in point:
        return f"本步在{names('after')}的解锁目标之后"
    return ""
