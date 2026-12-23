"""Read partner conversations in quest-object order, with choices scoped to each asset."""

from __future__ import annotations

from collections import defaultdict

from ..sources.reviewed import matches_sources
from ..sources.visit_chats import (
    AUDIT,
    EXIT,
    PARALLEL,
    SCENES,
    STEPS,
    TIPS,
    keys_for,
    project_scene,
    reviewed_chats,
    scene_group,
    signature,
)
from .city_route import require

# Two public recordings of 铃's route, each covering part of 《安比的拜访》. They show what was played, not which node
# requested it, and neither runs from the first step to the last.
MEETING_LOG = "https://www.youtube.com/watch?v=_hkOqhArICM"
INVITATION_LOG = "https://www.bilibili.com/video/BV1dM1qzhEUp/"
OBSERVED = {
    225070101: dict(source=INVITATION_LOG, at=[3, 24], seen="任务页列出目标，前往工作间与伊埃斯交谈"),
    225070102: dict(source=INVITATION_LOG, at=[30, 63], seen="打开私信联系安比，最后出现《安比的困扰》的日程选择"),
    225070103: dict(source=MEETING_LOG, at=[330, 534], seen="打招呼、聊正事、回忆对白、末句依次播放"),
    225070104: dict(source=MEETING_LOG, at=[534, 603], seen="仍显示同名目标，邀约说明关闭后委托从任务页消失"),
}


def visit_chats(reader, index):
    """Unreviewed bundles keep the existing invitation and memory view."""
    visit = index.steps.get(4025207, {}).get("partner_visit")
    if not visit or reader.manifest.get("source_version") != "3.4.0" or not reader.has_member(AUDIT):
        return None
    proof = reviewed_chats()
    if not matches_sources(reader.manifest, proof):
        return None
    require(visit["steps"] == list(STEPS) and visit["objects"] == list(STEPS.values())
            and visit["parent"] == 10050062 and visit["partner"] == 101011 and visit["npc"] == 100172041
            and visit["name"] == "安比" and visit["memory"]["media"] == "perform:10040001",
            "安比的会面关联发生变化")
    for step, tag in STEPS.items():
        q = index.steps[step]
        require(q["parent"] == visit["parent"] and q["city_targets"] == [tag] and not q["city_events"]
                and not q["completion"]["terms"] and not q["activation"]["terms"]
                and [n for n, s in index.steps.items() if tag in s.get("city_targets", ())] == [step],
                "伙伴站位不唯一，或新增了会面事件或条件")
    groups = defaultdict(list)
    wanted = {k for prefix in SCENES for k in keys_for(prefix)}
    for row in reader.rows(AUDIT):
        prefix = scene_group(row)
        if prefix or row["source_key"] in wanted:
            require(prefix, "会面原文与场次不符")
            groups[prefix].append(row)
    scenes = []
    tips = []
    for prefix, (step, media, _) in SCENES.items():
        group = proof["groups"][prefix]
        order = project_scene(prefix, groups[prefix], group)
        rows = {r["source_key"]: r for r in groups[prefix]}
        lines = []
        for key, note in order.items():
            row = rows[key]
            if "visit_context" in row:
                require(row["visit_context"] == note and row["agent_id"] == "1011"
                        and row["context_status"] == "partner_visit", "伙伴对话与归属证据不符")
            if key in (EXIT, PARALLEL):
                tip, enabled, position, source = TIPS[note["transition"]]
                tips.append(dict(source_key=key, text=row["text"], **note, tip=tip, enabled=enabled,
                                 position=position, loading_key=source, script_request=key == EXIT))
                continue
            lines.append(dict(source_key=key, text=row["text"], speaker=row["speaker"],
                              **{k: note[k] for k in ("at", "choice", "depth", "order", "target", "boundary")
                                 if k in note}))
        scenes.append(dict(
            step=step, object=STEPS[step], position=proof["targets"][str(step)]["position"], actor=group["actor"],
            media=list(media), lines=lines, scripts=[
                {k: v for k, v in s.items() if k not in ("sections", "occurrences")} for s in group["scripts"]
            ],
        ))
    return dict(source=AUDIT, projection_sha256=signature(proof), scope="quest_object_comparison",
                trigger_verified=False, state_write_verified=False, historical_call_verified=False,
                targets=proof["targets"], scenes=scenes, tips=tips)


def chat_text(chats, title, *, detail=False, memory=()):
    """The second chat at the first target and the two tips are not new steps.

    The recorded meeting plays the memory at the last target, before its closing line.
    """
    result = [
        "**玩具店旁的对话**", "",
        "安比起初还拿着汉堡。第二个任务目标写明，吃完汉堡才和她聊「正事」。"
        f"三个目标的先后见[公开录像]({MEETING_LOG})（5:30 至 8:54），每段内的选项和回答按脚本核对。", "",
    ]
    previous = None
    for scene in chats["scenes"]:
        step = scene["step"]
        if step == previous:
            result.extend(["*同一站位还有一段汉堡推荐。它与前一段的先后未定。*", ""])
        else:
            result.extend([f"**{title(step)}**", ""])
        previous = step
        if detail:
            media = "、".join(f"`{n}`" for n in scene["media"])
            result.extend([f"任务 `{step}` 的目标 `{scene['object']}` 与演出 {media} 的注视对象相同。", ""])
        if scene is chats["scenes"][-1]:
            result.extend(memory)
        last_depth = 0
        for row in scene["lines"]:
            if row["depth"] < last_depth and row["choice"] == 1:
                result.extend(["*两条分支在这里汇合。*", ""])
            if row["choice"]:
                result.extend([f"- **选项 {row['choice']}**　{row['text']}", ""])
            else:
                if any([s, j + 1] == row["at"] for script in scene["scripts"] for s, j, _ in script["trust"]):
                    result.extend(["*两项回复都先进入安比的信赖界面，再听到同一句回答。*", ""])
                indent = "  " if row["depth"] else ""
                result.extend([f"{indent}**{row['speaker']}**　{row['text']}", ""])
            last_depth = row["depth"]
            if detail and row.get("boundary"):
                result.extend([f"*{row['boundary']}。*", ""])
        if len(scene["media"]) > 1:
            result.extend(["*两份演出共用这一句原文，仅列一次。*", ""])
        for tip in chats["tips"]:
            if tip.get("media") == scene["media"] and tip["script_request"]:
                result.extend([f"*对话结束时请求的加载提示*　{tip['text']}", ""])
    if detail:
        for tip in chats["tips"]:
            usage = "本段退出时请求，未指定落点" if tip["script_request"] else "仅文字一致，未找到本段调用，指定落点关闭"
            result.extend([f"转场 `{tip['transition']}` · 加载页 `{tip['tip']}`　{usage}。", ""])
    return result
