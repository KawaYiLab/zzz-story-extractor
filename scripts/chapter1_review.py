"""Versioned reading notes for 疑云暗涌. These never create a quest call or move a corpus line."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

from zzz_story.clean import clean_text
from zzz_story.playback.city_letters import review_letter
from zzz_story.playback.message_threads import MESSAGES
from zzz_story.playback.preview import letter_text, line_text
from zzz_story.playback.reading_links import task_anchor
from zzz_story.playback.voice import reading

_WIKI = "https://zenless-zone-zero.fandom.com/wiki/Doubts_Arise#Dialogue"
_GUIDE = "https://game8.jp/zenless/609169"


@dataclass(frozen=True)
class Scene:
    media: int
    label: str
    wise: tuple[str, str]
    belle: tuple[str, str] | None = None
    mode: str = "comparison"


@dataclass(frozen=True)
class Beat:
    step: int
    note: str
    scenes: tuple[Scene, ...] = ()
    message: int | None = None
    guide: int | None = None


# Both endpoints below are literal source-key suffixes, never an ID range to expand.
_BEATS = (
    Beat(10020143, "睡醒后，汀曼大师发来求助。消息本身有分支，具体发送时机由公开流程对照。", message=99005),
    Beat(
        10020160,
        "先看主角对咖啡的疑问，再看汀曼大师怎样把送咖啡的事情交给店长。",
        (
            Scene(30100082, "读完私信", ("0082_02", "0082_04"), ("0082_01", "0082_03")),
            Scene(30100086, "汀曼大师与活动宣传员", ("0086_01", "0086_21")),
        ),
    ),
    Beat(
        10020166,
        "任务要求送出三杯咖啡。三位客人各自有一段对话，彼此的交谈顺序没有固定下来。",
        (
            Scene(30100083, "激动的男生", ("0083_01", "0083_05"), mode="unordered"),
            Scene(30100084, "随性的女生", ("0084_01", "0084_05"), mode="unordered"),
            Scene(30100085, "怕苦的男人", ("0085_01", "0085_05"), mode="unordered"),
        ),
    ),
    Beat(
        10020164,
        "送完咖啡后，宣传员邀请店长到协会俱乐部体验游戏。",
        (Scene(30100087, "回复活动宣传员", ("0087_01", "0087_17")),),
    ),
    Beat(10020161, "两步的目标都写着去喝咖啡。前一步检查咖啡店的菜单引导。", guide=22),
    Beat(
        10020162,
        "后一步仍是喝咖啡。离开咖啡店时，主角想起要开车去光映广场。",
        (Scene(30100088, "离开咖啡店", ("0088_01", "0088_01")),),
    ),
    Beat(
        10020165,
        "开车到达俱乐部后，宣传员会指引店长去前台。",
        (Scene(30100093, "抵达 HIA 俱乐部", ("0093_01", "0093_10")),),
    ),
    Beat(
        10020182,
        "选择「现在就体验！」可直接看实战模拟引导。选择「逛一会儿再来」后，再找柏莎时还有一段简短的确认。",
        (
            Scene(30100094, "初次登记", ("0094_01", "0094_16")),
            Scene(30100164, "暂缓后再次登记", ("0164_01", "0164_03"), mode="retry"),
        ),
        guide=227,
    ),
    Beat(10020169, "本步检查「实战模拟室」的对战进度。完成一次对战后，回到前台。"),
    Beat(
        10021170,
        "柏莎先问体验如何，再介绍训练记录。这里是同一场景的前半段。",
        (Scene(30100178, "体验结束，领取训练记录", ("0095_01", "0095_16"), ("0095_01", "0095_15")),),
    ),
    Beat(
        10021171, "前台交谈结束后满足引导的任务条件。这一步要了解代理人晋升，之后才再次向柏莎询问奖品。", guide=150
    ),
    Beat(
        10020183,
        "回到前台后，柏莎发现店长还可以领取一份特殊奖品。",
        (Scene(30100095, "领取家用 VR 测试机", ("0095_17", "0095_35"), ("0095_17", "0095_34")),),
    ),
    Beat(
        10020184,
        "接下来回录像店。这段对俱乐部的感想单列补读，出现的具体位置待核实。",
        (Scene(30100165, "离开俱乐部时的感想", ("0165_01", "0165_02"), ("0165_01F", "0165_02F"), "related"),),
    ),
    Beat(
        10020163,
        "主角带着盒子回家，讲起俱乐部的经历。家人聊完测试机，又提到该整理一下最近要办的事。",
        (
            Scene(30100100, "盒子里的测试机", ("0100_01", "0100_28"), ("0100_02", "0100_29")),
            Scene(30100131, "整理待办事项", ("0131_01", "0131_07"), ("0131_02", "0131_08")),
        ),
    ),
    Beat(
        10021102,
        "引导的开放条件要求上一步已经完成。前后两次找家人交谈都指向相同的两个对象，不能只靠站位区分。",
        guide=65,
    ),
    Beat(
        10020196,
        "这次问的是猫又。选择查看消息或再等等会写入不同的对话结果。",
        (Scene(30100130, "猫又有没有来消息", ("0130_01", "0130_09"), ("0130_02", "0130_10")),),
        message=90102,
    ),
    Beat(10020119, "猫又快到六分街了。到店门口迎接她后，再继续看邦布的录像。"),
)
_EXCLUDED = (
    Scene(30100027, "活动现场发卡包", ("0027_01", "0027_08")),
    Scene(30100029, "家人已代拆包裹", ("0029_01", "0029_08"), ("0029_01F", "0029_08")),
)
# Recomputed against MessageConfig in the local 3.4.0 data manifest. Do not
# derive these from the same exported SMS rows that they are meant to check.
_THREADS = {
    99005: (10048, "汀曼大师", "2b8ea1981f13b22d961fe490f64a1558aa056870dae86f72eb2e6b2c2d4bbf0a"),
    90102: (10005, "猫又", "d1cc19e51e566932539fb53b2583ebc65cc65c87d83a97b9bf8ef21abb1a472e"),
}


def _check_chain(index, by_step):
    for beat in _BEATS:
        row = by_step.get(beat.step)
        if not row or row["chapter"] != "Chapter01" or row["parent"] != 100301000:
            return False
        if beat.guide:
            groups = row.get("tutorial", {}).get("groups", ())
            if len(groups) != 1 or groups[0]["group"] != beat.guide:
                return False
            gate = groups[0].get("gate", {})
            if gate.get("step") != row["previous"] or gate.get("state") != 3:
                return False
    for a, b in pairwise(_BEATS):
        first, last = by_step[a.step], by_step[b.step]
        if (
            first.get("next") != b.step
            or last.get("previous") != a.step
            or first["chain"] != last["chain"]
            or first["offset"] + 1 != last["offset"]
            or first.get("city_path", {}).get("next") != [b.step]
            or last.get("city_path", {}).get("previous") != [a.step]
        ):
            return False
    objective = index.legacy.get("objective:10020166", {})
    return (
        objective.get("count") == 3
        and objective.get("targets") == by_step[10020166].get("city_targets") == [2318, 2334, 2320]
        and by_step[10020163].get("city_targets") == by_step[10020196].get("city_targets") == [2324, 2325]
        and by_step[10020169].get("training", {}).get("quest") == 100400001
        and by_step[10020119].get("next") == 10020112
        and any(m.get("recording") == 1011011 for m in by_step.get(10020112, {}).get("comparisons", ()))
    )


def _matches_scene(scene, index, locations, routes):
    token = f"perform:{scene.media}"
    if token not in locations:
        return False
    owner, page, _, record = locations[token]
    item = index.media[token]
    if owner != "Chapter01" or page != "Chapter01-unplaced" or not item.get("dialogue"):
        return False
    for side, pair in (("F", scene.belle or scene.wise), ("M", scene.wise)):
        seq = record["routes"].get(side)
        if not seq:
            return False
        ends = (routes[side][seq[0]]["source_key"], routes[side][seq[-1]]["source_key"])
        if ends != tuple("MainChat_Chapter01_" + suffix for suffix in pair):
            return False
    return True


def _matches_choices(actions):
    for token, name in ((30100094, "TimeGroup"), (30100164, "TimeGroup"), (30100130, "TalkChoosen")):
        for side in ("F", "M"):
            writes = [
                v
                for v in actions
                if v["media"] == f"perform:{token}"
                and v["side"] == side
                and v["kind"] == "write"
                and v["name"] == name
            ]
            if (
                len(writes) != 2
                or {v["value"] for v in writes} != {0, 1}
                or not all(v.get("when") for v in writes)
            ):
                return False
    return True


def _messages(reader):
    if not reader.has_member(MESSAGES):
        return {}
    groups = {str(group): [] for group in _THREADS}
    for row in reader.rows(MESSAGES):
        if row.get("thread_id") in groups:
            groups[row["thread_id"]].append(row)
    result = {}
    for group, (contact, name, digest) in _THREADS.items():
        link = {"contact": contact, "group": group, "script_sha256": digest}
        tracks = {side: review_letter(groups[str(group)], link, side) for side in ("F", "M")}
        if all(track and track["route"][0].get("sender") == name for track in tracks.values()):
            result[group] = tracks
    return result


def _scene_link(scene, locations, side):
    _, page, anchor, _ = locations[f"perform:{scene.media}"]
    return f"[{scene.label}]({page}-{side}.md#{anchor})"


def _message_text(group, data, side):
    title = _THREADS[group][1]
    body = [f"**私信 · {title}**", ""]
    if group not in data:
        return [*body, "*未能完整核实这组消息的来源，此处省略。*", ""]
    thread = data[group][side]
    body.extend(letter_text(thread["route"]))
    if thread["detached"]:
        body.extend(["*另有一条相同的结尾找不到入口，此处只读一次。*", ""])
    if any(v.get("open_to") for v in thread["route"]):
        body.extend(["*两种回复都有回信。回信所指的下一段未收录，私信到此为止。*", ""])
    return body


def _record(beat, locations, messages):
    scenes = []
    for scene in beat.scenes:
        token = f"perform:{scene.media}"
        _, _, anchor, item = locations[token]
        scenes.append(dict(media=token, mode=scene.mode, label=scene.label, anchor=anchor, routes=item["routes"]))
    row = dict(
        method="manual_review",
        review_status="context_only",
        context_only=True,
        trigger_verified=False,
        step=beat.step,
        note=beat.note,
        scenes=scenes,
        sources=[_WIKI, _GUIDE],
    )
    if beat.guide:
        row["guide"] = beat.guide
    if beat.message in messages:
        row["message"] = {"group": beat.message, "routes": messages[beat.message]}
    return row


_PARTS = {
    10020143: ("coffee", "汀曼大师的求助"),
    10020165: ("hia", "HIA 俱乐部的体验活动"),
    10020184: ("home", "把测试机带回家"),
    10020196: ("cat", "猫又的消息"),
}


def _page(index, quests, locations, routes, messages, side):
    name, other, label = ("铃", "M", "哲") if side == "F" else ("哲", "F", "铃")
    body = [
        f"# 疑云暗涌 · {name}视角",
        "",
        f"[返回目录](README.md) · [切换到{label}视角](Chapter01-review-{other}.md) · "
        f"[第一章回放](Chapter01-{side}.md) · [逐步对照](Chapter01-review.jsonl)",
        "",
        "从汀曼大师的求助到猫又抵达六分街。任务前后关系和界面提示来自本机配置。"
        "对白和私信按公开流程人工对照，发起这些对话的脚本仍待核实。缩进表示选中后才会看到的内容。",
        "",
        " · ".join(f"[{title}](#{anchor})" for anchor, title in _PARTS.values()),
        "",
    ]
    for beat in _BEATS:
        if part := _PARTS.get(beat.step):
            body.extend([f'<a id="{part[0]}"></a>', "", "## " + part[1], ""])
        quest = quests[beat.step]
        task = f"Chapter01-{side}.md#{task_anchor(beat.step)}"
        title = clean_text(quest["target"], side).text
        body.extend([f'<a id="review-{beat.step}"></a>', "", f"### [{title}]({task})", "", beat.note, ""])
        for scene in beat.scenes:
            link = _scene_link(scene, locations, side)
            lines = reading(index.media[f"perform:{scene.media}"], routes[side], side)
            if scene.mode in ("unordered", "retry", "related"):
                body.extend([f"<details><summary>{scene.label}</summary>", "", f"原文　{link}", ""])
            else:
                body.extend([link, ""])
            body.extend(line_text(lines, side=side))
            if scene.mode != "comparison":
                body.extend(["</details>", ""])
        if beat.guide:
            body.extend([f"[查看这一步的界面提示]({task})", ""])
        if beat.step == 10021171:
            gate = {"id": 1040140335, "kind": 3014, "step": 10021170, "state": 3}
            extras = index.steps[10021170].get("city_guide_gates", ())
            required = index.steps[beat.step]["city_tutorial"]["groups"][0]
            if required.get("gate") == gate and {g["group"] for g in extras if g["gate"] == gate} == {
                160,
                161,
                162,
            }:
                body.extend(
                    [
                        "与柏莎交谈后，[另外三组提示](city-tasks.md#guides-10021170)也满足了任务进度要求。"
                        "这一步只检查晋升引导，不能把三组提示都算作必经步骤。",
                        "",
                    ]
                )
        if beat.message:
            if beat.message == 90102:
                body.extend(
                    [
                        "#### 选择「查看猫又有没有发消息」后",
                        "",
                        "*公开流程在这里接到私信。选「再等等吧」会结束本次交谈，收信时机待核实。*",
                        "",
                    ]
                )
            body.extend(_message_text(beat.message, messages, side))
    body.extend(
        [
            f"接下来　[和猫又继续看录像](Chapter01-{side}.md#{task_anchor(10020112)}) · "
            "[第一次邀请与再次搭话](city-choices.md#compare-10020119-10020112)",
            "",
            "## 两段容易混在一起的对话",
            "",
            "这一段的任务说明要求送咖啡，主角还在俱乐部领到了测试机。另有发卡包、家人已经拆开包裹的对话。"
            "这些细节对不上，暂时单列，也不推断它们属于哪个版本。",
            "",
            " · ".join(_scene_link(scene, locations, side) for scene in _EXCLUDED),
            "",
            f"对照来源　[任务与对话记录]({_WIKI}) · [第一章流程]({_GUIDE})",
            "",
        ]
    )
    return "\n".join(body)


def chapter_review(reader, index, tasks, locations, routes, actions, quests):
    """Keep the entire comparison out of the playback index and all coverage statistics."""
    if reader.manifest.get("source_version") != "3.4.0":
        return {}, []
    by_step = {r["step"]: r for r in tasks}
    if not _check_chain(index, by_step) or not _matches_choices(actions):
        return {}, []
    scenes = [scene for beat in _BEATS for scene in beat.scenes]
    if not all(_matches_scene(scene, index, locations, routes) for scene in (*scenes, *_EXCLUDED)):
        return {}, []
    messages = _messages(reader)
    pages = {f"Chapter01-review-{s}.md": _page(index, quests, locations, routes, messages, s) for s in ("F", "M")}
    return pages, [_record(beat, locations, messages) for beat in _BEATS]
