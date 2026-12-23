"""Reconcile the continue-story navigation prompt with the actual completion test."""

from __future__ import annotations

import struct
from collections import defaultdict

from ..sources.legacy_tables import _table
from .tracks import threshold

_PROMPTS = {"QuestGuidMainQuest_OVA": "继续「独家视界」", "QuestGuidMainQuest_MainStoryOVA": "继续主线剧情"}


def _segments(steps, key, chains, parents):
    """Resolve an exact final objective or the whole parent, never a guessed final action."""
    step = steps[key]
    target = threshold(step["completion"])
    path = step.get("city_path", {})
    if (
        not target
        or step["completion"]["terms"][0].get("kind") != 3014
        or not step["parent"]
        or len(path.get("next", [])) != 1
        or len(path.get("previous", [])) != 1
    ):
        return None
    previous = path["previous"][0]
    following = path["next"][0]
    if any(
        k not in steps or steps[k]["parent"] != step["parent"] or steps[k].get("city_path", {}).get(field) != [key]
        for k, field in ((previous, "next"), (following, "previous"))
    ):
        return None
    if target in parents:
        if target in steps or target == step["parent"]:
            return None
        groups = sorted(parents[target])
        scope = "parent"
    elif (
        target in steps
        and steps[target]["parent"]
        and steps[target]["parent"] != step["parent"]
        and steps[target]["open_end"]
    ):
        groups = [steps[target]["chain"]]
        scope = "step"
    else:
        return None
    segments = []
    for start in groups:
        keys = sorted(chains[start], key=lambda k: steps[k]["offset"])
        if (
            not keys
            or start != keys[0]
            or not steps[start]["open_start"]
            or not steps[keys[-1]]["open_end"]
            or len({steps[k]["parent"] for k in keys}) != 1
            or scope == "step"
            and keys[-1] != target
        ):
            return None
        for i, k in enumerate(keys):
            member = steps[k]
            links = member.get("city_path", {})
            if (
                member["offset"] != i
                or member["subquests"]
                or links.get("previous") != keys[max(i - 1, 0) : i]
                or links.get("next") != keys[i + 1 : i + 2]
                or member["resource_groups"]
                and member["resource_groups"] != step["resource_groups"]
            ):
                return None
        segments.append(keys)
    if not segments:
        return None
    return {
        "condition": step["completion"]["terms"][0]["id"],
        "target": target,
        "scope": scope,
        "segments": segments,
        "previous": previous,
        "next": following,
    }


def _group(steps):
    chains = defaultdict(list)
    parents = defaultdict(set)
    for key, step in steps.items():
        chains[step["chain"]].append(key)
        if step["parent"]:
            parents[step["parent"]].add(step["chain"])
    return chains, parents


def connect_resume(index, assets, text):
    if "QuestGUIDInteract" not in assets.tables:
        return
    try:
        labels = {}
        for k, row in _table(assets, "QuestGUIDInteract").items():
            name = row.text(1)
            number = row.number(2)
            if name not in _PROMPTS or k not in index.steps or number <= 0:
                continue
            raw = text.get(name)
            if not raw or not raw.endswith(_PROMPTS[name]) or "<Action:MainCityFollowQuest>" not in raw:
                continue
            labels[k] = {"text_key": name, "label": _PROMPTS[name], "guide": number}
    except (ValueError, IndexError, KeyError, TypeError, struct.error):
        return
    groups = _group(index.steps)
    linked = 0
    for key, label in labels.items():
        if proof := _segments(index.steps, key, *groups):
            index.steps[key]["city_resume"] = {**label, **proof}
            linked += 1
    index.diagnostics["city_resume"] = {"steps": linked}


def check_resume(index):
    marked = {key: s["city_resume"] for key, s in index.steps.items() if "city_resume" in s}
    if len(marked) != index.diagnostics.get("city_resume", {}).get("steps", 0):
        raise ValueError("继续剧情的任务数不符")
    if not marked:
        return
    if "QuestGUIDInteract" not in index.diagnostics["data"]["tables"]:
        raise ValueError("继续剧情缺少引导配置")
    groups = _group(index.steps)
    for key, row in marked.items():
        proof = _segments(index.steps, key, *groups)
        label = _PROMPTS.get(row["text_key"])
        if (
            not label
            or type(row["guide"]) is not int
            or row["guide"] <= 0
            or not proof
            or row != {**proof, "label": label, "text_key": row["text_key"], "guide": row["guide"]}
        ):
            raise ValueError(f"继续剧情的完成条件或任务段不符 {key}")


def step_keys(step):
    return [k for seq in step.get("city_resume", {}).get("segments", ()) for k in seq]
