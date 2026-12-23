"""Versioned reading comparison. Never add a guessed caller for a registered conversation."""

from __future__ import annotations

from itertools import pairwise

from zzz_story.playback.city_letters import MESSAGES, review_letter
from zzz_story.playback.preview import letter_text, line_text
from zzz_story.playback.reading_links import task_anchor
from zzz_story.playback.voice import reading

_STEPS = {
    10020037: [200003, 200004],
    10020015: [200043],
    10020016: [],
    10020054: [200005],
    10020038: [200044, 200045],
}
# Record the route selected by each script, including the reversed suffix on
# the camera thought. A similar-looking key from Chapter00 is a different scene.
_SCENES = {
    3000035: ("MainChat_Chapter00_0035_", {"F": "01F 02F", "M": "01 02"}),
    30000004: ("MainChat_Chapter000_0004_", {"F": "03 04 05 07 09", "M": "02 04 05 06 08"}),
    30000010: ("MainChat_Chapter000_0010_", {"F": "01", "M": "01F"}),
    3000028: ("MainChat_Chapter00_0028_", {"F": "05 06 07 08 09", "M": "01 02 03 04 04_01"}),
}
# MessageGroupConfig + ordered MessageConfig columns in the local 3.4.0 release.
_LETTER = {
    "group": 99002,
    "contact": 999,
    "script_sha256": "32a0d387ae39893ae1270bef56d4bebcb1e2122b0e60c51071254d67452ef4c9",
}


def _tasks_match(steps):
    for key, targets in _STEPS.items():
        step = steps.get(key, {})
        if step.get("parent") != 100300001 or step.get("city_targets", []) != targets:
            return False
    for a, b in pairwise(_STEPS):
        if steps[a]["city_path"]["next"] != [b] or steps[b]["city_path"]["previous"] != [a]:
            return False
    photo = steps[10020054].get("city_photo", {})
    return (
        "city_photo" not in steps[10020016]
        and photo.get("target") == 200005
        and photo.get("name") == "小黑"
        and photo.get("group") == 4
        and any(
            g["group"] == 13 and g["gate"] == dict(id=30100196, kind=3010, step=10020054, state=1)
            for g in steps[10020054].get("city_guide_gates", ())
        )
    )


def _scenes(index, locations, route, side):
    result = {}
    for key, (prefix, keys) in _SCENES.items():
        token = f"perform:{key}"
        if token not in locations:
            return None
        chapter, page, anchor, record = locations[token]
        item = index.media[token]
        if chapter != "Chapter00" or page != "Chapter00-unplaced" or not item.get("dialogue"):
            return None
        lines = reading(item, route, side)
        if [r["line_id"] for r in lines] != record["routes"].get(side) or [r["source_key"] for r in lines] != [
            prefix + k for k in keys[side].split()
        ]:
            return None
        if key == 3000028:
            proof = item["dialogue"][item["assets"][side]]
            if proof.get("city_actor", {}).get("object") != {"M": 200003, "F": 200004}[side]:
                return None
        result[key] = [f"[查看原文]({page}-{side}.md#{anchor})", "", *line_text(lines, side=side)]
    return result


def _passage(side, scenes, letter):
    name, partner = ("铃", "哲") if side == "F" else ("哲", "铃")

    def task(key, label):
        return f"[{label}](Chapter00-{side}.md#{task_anchor(key)})"

    body = [
        f'<a id="cat-{side}"></a>',
        "",
        f"**{name}视角**",
        "",
        f"**一　{task(10020037, '去街角找' + partner)}**",
        "",
    ]
    if letter and not letter["detached"]:
        body.extend(
            [
                "这封私信的署名按两个视角的任务说明核对。两项回复任选其一，后面都会收到同样的两条消息。",
                "",
                *letter_text(letter["route"]),
            ]
        )
    body.extend(
        [
            *scenes[3000035],
            f"**二　{task(10020015, '摸摸小猫')}**",
            "",
            *scenes[30000004],
            f"**三　{task(10020016, '准备拍照')} → {task(10020054, '给小黑拍照')}**",
            "",
            "任务栏连续两次写着「给小猫拍照」。后一步才检查拍摄结果，相机操作提示也与这一步关联。"
            "下面的独白提到了取景，具体在按下快门之前还是之后仍待核实。",
            "",
            *scenes[30000010],
            f"**四　{task(10020038, '把照片拿给' + partner + '看')}**",
            "",
            *scenes[3000028],
        ]
    )
    return body


def cat_review(reader, index, locations, routes, quests, *, observations=None):
    """Return a separate manual sequence only when both perspectives still agree."""
    if reader.manifest["source_version"] != "3.4.0" or not _tasks_match(index.steps):
        return []
    events = (
        [r for r in reader.rows(MESSAGES) if r["thread_id"] == str(_LETTER["group"])]
        if reader.has_member(MESSAGES)
        else []
    )
    body = [
        '<a id="cat-photo"></a>',
        "",
        "## 街角的小黑",
        "",
        "[铃视角](#cat-F) · [哲视角](#cat-M)",
        "",
        "从街角会合到拿照片给家人看，五个步骤有连续的任务连接。"
        "以下按任务说明和公开流程对照私信与对白，尚未找到直接发起这些对话的脚本。",
        "",
        "> 「拍好了」为什么放在最后？这段对话用的角色对象属于最初的街角会合，"
        "与拿照片给家人看的任务对象不同。按对象编号匹配会让家人先看照片，玩家才去拍照。"
        "这里按对白含义单独列出，保留这处冲突。",
        "",
        "对照来源　[序章幕间对话](https://zenless-zone-zero.fandom.com/wiki/Prologue%3A_Intermission#Dialogue)"
        " · [收回录像带后的操作流程](https://www.gamersky.com/handbook/202407/1782865_6.shtml)",
        "",
    ]
    letters = {}
    for side in ("F", "M"):
        if not (scenes := _scenes(index, locations, routes[side], side)):
            return []
        letter = review_letter(events, _LETTER, side, quest=quests.get(10020037))
        if letter and not letter["detached"]:
            letters[side] = letter
        body.extend(_passage(side, scenes, letter))
    if observations is not None and len(letters) == 2:
        observations.append(dict(
            step=10020037,
            context_only=True,
            trigger_verified=False,
            scenes=[],
            message=dict(group=_LETTER["group"], routes=letters),
        ))
    return body
