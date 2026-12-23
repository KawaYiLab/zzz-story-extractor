"""Collect replay and script evidence for an editorial reading without creating task edges."""

from __future__ import annotations

from collections import defaultdict

from .city_route import require
from .level_dialogue import anchor
from .voice import reading


def transition_continuations(tips, scenes, narrative, effects):
    """Join an exit's opening narration to a unique first spoken line on both routes.

    The FileCfg text key, route variants, scene, asset and script address all
    matter. A shared transition ID or a similar line of text alone is insufficient.
    """
    openings = defaultdict(list)
    for token, row in scenes.items():
        if not row.get("routes"):
            continue
        for side, route in row["routes"].items():
            if route and (first := narrative.get(route[0])):
                if first.get("line_type") == "dialogue" and first.get(
                    "selected_variant"
                ) in (None, side):
                    openings[
                        first["chapter"], first["family"], first["scene"], side
                    ].append((token, first))
    found = defaultdict(lambda: defaultdict(list))
    for tip in tips:
        token, side = tip["media"], tip["side"]
        if (
            token not in scenes
            or tip["when"] != "exit"
            or not (line := narrative.get(tip["line"]))
        ):
            continue
        if (
            line["line_no"] != 1
            or line["line_type"] != "narration"
            or line["family"] != "MainChat"
            or line["source_key"] != tip["source_key"]
            or line.get("selected_variant") not in (None, side)
        ):
            continue
        matches = openings[line["chapter"], line["family"], line["scene"], side]
        if len(matches) != 1 or matches[0][0] == token:
            continue
        dest, first = matches[0]
        exits = [
            e
            for e in effects.get(token, {}).get(side, ())
            if e["kind"] == "exit"
            and e["at"] == tip["at"]
            and e["asset"] == tip["asset"]
            and e["transition"] == tip["transition"]
        ]
        if (
            len(exits) == 1
            and exits[0].get("conditional") is True
            and exits[0].get("paths")
        ):
            found[token, dest, tip["transition"], tip["source_key"]][side].append(
                dict(
                    at=tip["at"],
                    narration=tip["line"],
                    first=first["line_id"],
                    first_number=first["line_no"],
                    variant=first.get("selected_variant"),
                    paths=exits[0]["paths"],
                    when=exits[0].get("when"),
                )
            )
    for (token, dest, transition, key), pair in found.items():
        if not all(len(pair.get(s, ())) == 1 for s in ("F", "M")):
            continue
        a, b = pair["F"][0], pair["M"][0]
        numbers = {a["first_number"], b["first_number"]}
        if a["first"] == b["first"]:
            if numbers != {2}:
                continue
        elif numbers != {2, 3} or (a["variant"], b["variant"]) != ("F", "M"):
            continue
        yield dict(
            media=token,
            following=dest,
            transition=transition,
            source_key=key,
            context_only=True,
            trigger_verified=False,
            routes={s: pair[s][0] for s in ("F", "M")},
        )


def source_scene(index, token, routes, facts):
    """Keep actual source lines, including loading-page keys without a story line ID."""
    item = index.media[token]
    ids, tips = {}, {}
    for side, selected in routes.items():
        lines = reading(item, selected, side)
        ids[side] = [r["line_id"] for r in lines]
        for line in lines:
            for _, note in line.get("_after", ()):
                if isinstance(note, dict) and (page := note.get("loading")):
                    tips.setdefault(side, []).append(
                        dict(
                            line_id=page.get("lines", {}).get(side),
                            source_key=page["source_key"],
                            transition=page["transition"],
                            at=page["at"],
                        )
                    )
    result = dict(media=token, kind=item["kind"], facts=facts, routes=ids)
    if tips:
        result["loading"] = tips
    return result


def level_sources(chapter, labels, rows):
    """Multiple calls can reference the same text in one battle. Keep every witness."""
    result = defaultdict(list)
    for source, cues in rows:
        for cue in cues:
            if cue["chapter"] == chapter and cue["step"] in labels:
                result[cue["step"]].append(
                    dict(
                        file=source,
                        anchor=anchor(cue),
                        step=cue["step"],
                        level=cue["level"],
                        media=cue["media"],
                        event=cue["event"],
                        area=cue["area"],
                        node=cue["node"],
                        condition=cue["condition"],
                        mission=cue["mission"],
                        **{
                            k: cue[k]
                            for k in (
                                "triggers", "after", "macro", "path", "ports", "waits",
                                "threshold_group", "followup", "prerequisite", "positions",
                            )
                            if k in cue
                        },
                    )
                )
    return result


def _battle_position(row, facts):
    battle = facts["battle_link"]
    replay = facts["replay"]
    require(
        all(battle[k] == replay[k] for k in ("episode", "position")),
        "战斗与回放位置不符",
    )
    if battle.get("scope") == "interlude":
        external = facts.get("external_task") or {}
        require(
            not row["steps"]
            and external.get("chapter") != row["chapter"]
            and battle["tasks"] == [external.get("step")]
            and any(
                c.get("by_completion")
                and c.get("mission") in battle["missions"]
                and c.get("battles") == battle["battles"]
                and any(
                    t.get("quest") == c["mission"]
                    and t.get("state") == 3
                    and t.get("id") == c.get("condition")
                    for t in external["completion"]["terms"]
                )
                for c in external.get("commissions", ())
            ),
            "跨章战斗缺少原任务和委托完成条件",
        )
    elif not battle["tasks"]:
        require(
            not row["steps"]
            and battle.get("scope") in {"opening", "archive"}
            and battle.get("battles")
            and not battle.get("missions"),
            "无任务的战斗只能单列在回放区间",
        )
    else:
        require(
            set(battle["tasks"]).intersection(row["steps"]), "战斗归属与顺读区间冲突"
        )


def validate_positions(windows, entries, tasks, markers):
    """Check display positions against independent sources, never infer a missing connection."""
    steps = [s for w in windows for s in w["steps"]]
    require(
        len(steps) == len(set(steps)) and set(steps) == set(tasks), "顺读任务遗漏或重复"
    )
    for group in markers:
        wanted = [s for s in group["steps"] if s in tasks]
        require([k for k in steps if k in wanted] == wanted, "顺读与独立进度表不符")
    position = {k: i for i, k in enumerate(steps)}
    for key, task in tasks.items():
        if handoff := task.get("handoff"):
            prev = handoff["previous"]
            require(
                prev in tasks
                and position[prev] + 1 == position[key]
                and handoff["next"] == key
                and tasks[prev]["parent"] == handoff["requires"]
                and any(
                    t.get("id") == handoff["condition"]
                    and t.get("state") == 3
                    and t.get("quest") == handoff["requires"]
                    for t in task["activation"]["terms"]
                ),
                "跨任务衔接与前置条件不符",
            )
        if resume := task.get("resume"):
            start = position[key] + 1
            target = resume["target"]
            witness = task["completion"]["terms"]
            require(
                len(witness) == 1
                and witness[0].get("quest") == target
                and witness[0].get("state") == 3
                and witness[0]["id"] == resume["condition"]
                and len(resume["segments"]) == 1,
                "插入段的完成条件不符",
            )
            segment = resume["segments"][0]
            require(
                segment
                and steps[start : start + len(segment) + 1]
                == [*segment, resume["next"]],
                "插入段接回主线的位置不符",
            )
            if resume["scope"] == "parent":
                require(
                    all(tasks[s]["parent"] == target for s in segment),
                    "插入段父任务不符",
                )
            else:
                require(
                    resume["scope"] == "step" and segment[-1] == target,
                    "插入段末步不符",
                )
        if owner := task.get("subtask_of"):
            require(
                owner in tasks and position[owner] < position[key],
                "并列子任务缺少所属任务",
            )
        for prev in task.get("city_path", {}).get("previous", ()):
            if prev in tasks:
                require(
                    key in tasks[prev]["city_path"]["next"]
                    and position[prev] < position[key],
                    "顺读任务前置缺少反向后继",
                )
        for nxt in task.get("city_path", {}).get("next", ()):
            if nxt in tasks:
                require(
                    key in tasks[nxt]["city_path"]["previous"]
                    and position[key] < position[nxt],
                    "顺读任务方向或前置不符",
                )
    actual = []
    for row in windows:
        if join := row.get("joins_at"):
            require(
                join in tasks
                and len(row["steps"]) > 1
                and set(row["steps"]) == set(tasks[join]["city_path"]["previous"])
                and all(tasks[k]["city_path"]["next"] == [join] for k in row["steps"])
                and position[join] == position[row["steps"][-1]] + 1,
                "并列入口缺少共同后继",
            )
        for block in row["blocks"]:
            for scene in block["scenes"]:
                facts = scene["facts"]
                if replay := facts.get("replay"):
                    actual.append(
                        (
                            replay["episode"],
                            replay["position"],
                            scene["media"],
                            replay["entry"].get("archive_id"),
                            scene.get("kind"),
                        )
                    )
                if facts.get("battle_link"):
                    _battle_position(row, facts)
                if gap := facts.get("gap"):
                    actual.append(
                        (
                            gap["episode"],
                            gap["position"],
                            None,
                            gap.get("entry", {}).get("archive_id"),
                            scene.get("kind"),
                        )
                    )
    require(
        actual
        == [
            (
                e["episode"],
                e["position"],
                e["entry"]["media"],
                e["entry"].get("archive_id"),
                e.get("kind"),
            )
            for e in entries
        ],
        "顺读与回放目录的位置、缺口或顺序不符",
    )
