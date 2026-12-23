"""A separate, version-checked guide to the second half of the season finale."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

from zzz_story.playback.legacy_city import _reachable
from zzz_story.playback.preview import line_text
from zzz_story.playback.reading_links import task_anchor
from zzz_story.playback.voice import reading

_GUIDE = "https://gamewith.jp/zenless/495095"
_LOG = "https://www.backyrd.net/entry/20250424/1745499310"
_CHAPTER = "Chapter070"


@dataclass(frozen=True)
class Stop:
    step: int
    targets: tuple[int, ...]
    title: str
    scene: int | None = None
    clue: bool = False
    note: str = ""
    episodes: tuple[int, ...] = ()


# The spine is checked against both forward and backward edges. Side trips are
# deliberately not flattened into it. No identifier is inferred by incrementing.
_STOPS = (
    Stop(4070111, (600701043, 600701044), "录像店 · 薇薇安带来新线索", 807013012),
    Stop(4070112, (600701023,), "光映广场 · 雨果带走的监控", 807013013, True),
    Stop(4070113, (600701025, 600701027, 600701028), "找出联络用的黑色小鸟", 807013014),
    Stop(4070114, (600701029, 600701030), "回录像店 · 和薇薇安准备说辞", 807013015, True),
    Stop(4070123, (600701073, 600701074), "薇薇安的安排 · 准备赴宴", 807013029, True),
    Stop(4070115, (600701035,), "跟伯顿出发", 807013016, True, episodes=(12210706,)),
    Stop(4070116, (), "换到雨果的视角", episodes=(12210707, 12210708)),
    Stop(4070117, (600701038,), "雨果与莱卡恩 · 假死之后", 807013034, True, episodes=(12210709,)),
    Stop(4070118, (600701046, 600701047), "录像店 · 兄妹一起引路", 807013018),
    Stop(
        4070119,
        (600701048,),
        "港口 · 是否现在进入空洞",
        807013019,
        note="这次会合后要去销毁药剂。即使之前已经确认出发，这里仍可以暂缓。",
        episodes=(12210710, 12210711),
    ),
    Stop(4070120, (600701053, 600701054), "在录像店醒来", 807013021),
    Stop(4070121, (1017,), "上楼休息 · 老师留下的礼物", 807013022, True),
)

# An object shown by one conversation is the subject of the look cue in
# another. The cue pairs the scenes but cannot prove an automatic next call.
_OPTIONAL = (
    ("还没找到，先和薇薇安说话", None, 807013026, 600701024),
    ("拍下毛茸茸的小鸟", 807013024, 807013027, 600701062),
    ("拍下企鹅布", 807013025, 807013028, 600701063),
)
_PROGRESSION = {
    4070209: (1040140677, 10010703, 10106002, "雨果的心魔"),
    4070210: (1040140678, 10010704, 10106003, "以身作局"),
    4070119: (1040140679, 10010705, 5040606, "称颂与空洞"),
}
_CHOICES = {
    807013012: ("EnterMainQuest", "现在就去", "稍等一下", 8070108),
    807013029: ("EnterMainQuest", "准备好了！", "我再练习下…", None),
    807013018: ("EnterMainQuest", "我准备好了", "稍等一会", 8070112),
    807013019: ("EnterHollowQuest", "现在就进入吧", "稍等一会", None),
}


def _linear(tasks, keys, parent):
    if any(tasks.get(k, {}).get("chapter") != _CHAPTER or tasks[k].get("parent") != parent for k in keys):
        return False
    for a, b in pairwise(keys):
        first, last = tasks[a], tasks[b]
        if (
            first.get("chain") != last.get("chain")
            or first["offset"] + 1 != last["offset"]
            or first.get("next") != b
            or last.get("previous") != a
            or first.get("city_path", {}).get("next") != [b]
            or last.get("city_path", {}).get("previous") != [a]
        ):
            return False
    return True


def _chain(tasks):
    if not _linear(tasks, [s.step for s in _STOPS], 40701):
        return False
    for s in _STOPS:
        row = tasks[s.step]
        if row.get("city_targets") != list(s.targets) or (
            s.clue and f"perform:{s.scene}" not in row["context_only"]
        ):
            return False
    gate = tasks[4070116].get("resume", {})
    segments = gate.get("segments", ())
    if (
        (gate.get("target"), gate.get("scope"), gate.get("condition")) != (40702, "parent", 1040140673)
        or len(segments) != 2
        or [4070206] not in segments
        or tasks.get(4070206, {}).get("parent") != 40702
    ):
        return False
    main = next((seq for seq in segments if seq != [4070206]), [])
    if (
        main[:1] != [4070212]
        or main[-3:] != [4070209, 4070210, 4070211]
        or 4070206 in main
        or not _linear(tasks, main, 40702)
    ):
        return False
    for k, (condition, mission, battle, _) in _PROGRESSION.items():
        row = tasks[k]
        rule = row.get("completion", {})
        terms = rule.get("terms", [])
        if (
            rule.get("logic") != "single"
            or len(terms) != 1
            or any(
                terms[0].get(field) != value
                for field, value in dict(id=condition, kind=3014, quest=mission, state=3).items()
            )
            or len(row.get("commissions", ())) != 1
        ):
            return False
        ref = row["commissions"][0]
        if (ref["mission"], ref["condition"], ref.get("by_completion"), ref["battles"]) != (
            mission,
            condition,
            True,
            [battle],
        ):
            return False
    return True


def _branches(actions, scene):
    name, yes, no, transition = _CHOICES[scene]
    positive, negative = f"选「{yes}」", f"选「{no}」"
    if transition:
        negative = f"{positive} → 取消 或 {negative}"
        positive += " → 确认"
    relevant = [a for a in actions if a["media"] == f"perform:{scene}"]
    evidence = {}
    for side in ("F", "M"):
        group = [v for v in relevant if v["side"] == side]
        writes = [v for v in group if v["kind"] == "write"]
        exits = [v for v in group if v["kind"] == "exit"]
        if (
            len(writes) != 2
            or len(exits) != int(bool(transition))
            or len(group) != 2 + len(exits)
            or any(not v.get("conditional") or not v.get("paths") for v in group)
            or any(type(v["value"]) is not int for v in writes)
            or [(v["name"], v["value"], v.get("when")) for v in writes]
            != [(name, 1, positive), (name, 0, negative)]
        ):
            return None
        accepted, deferred = (v["paths"] for v in writes)
        if len(accepted) != 1 or len(accepted[0]) != 1 + int(bool(transition)):
            return None
        # The positive arm must require all confirmations. Deferring is
        # possible at the original menu and at each later confirmation.
        path = accepted[0]
        if any(p["branch"] != 0 for p in path) or deferred != [
            [*path[:i], {"at": path[i]["at"], "branch": 1}] for i in reversed(range(len(path)))
        ]:
            return None
        if transition:
            exit_ = exits[0]
            if (
                exit_["transition"] != transition
                or exit_["paths"] != writes[0]["paths"]
                or exit_.get("when") != positive
                or exit_.get("otherwise") != negative
                or exit_["at"] != [writes[0]["at"][0], writes[0]["at"][1] + 1]
            ):
                return None
        evidence[side] = [
            {f: a[f] for f in ("kind", "at", "name", "value", "transition", "when", "paths") if f in a}
            for a in group
        ]
    return evidence


def _staging(index, side):
    def marks(n):
        item = index.media[f"perform:{n}"]
        proof = item["dialogue"][item["assets"][side]]
        return _reachable(proof, side)[1]

    plaza = marks(807013013)
    if not {("show", 600701024), ("hide", 600701023)} <= plaza:
        return False
    for _, start, reply, tag in _OPTIONAL:
        if ("look", tag) not in marks(reply):
            return False
        if start:
            other = {k for _, _, _, k in _OPTIONAL if k != tag}
            if not {("show", tag), *(("hide", k) for k in other)} <= marks(start):
                return False
    return {
        ("position", "Main_Chapter070_FortuneSquare_PlayerPos_B130_InDialog_1"),
        ("show", 600701026),
        ("hide", 600701026),
    } <= marks(807013014) and ("position", "Main_Chapter070_Port_PlayerPos_B190_InDialog_1") in marks(807013019)


def _scene(index, locations, routes, number, clue):
    token = f"perform:{number}"
    item = index.media.get(token, {})
    if token not in locations or not item.get("dialogue"):
        return None
    chapter, page, anchor, r = locations[token]
    if chapter != _CHAPTER or page != (_CHAPTER if clue else _CHAPTER + "-unplaced"):
        return None
    for side, sibling in (("F", "哲"), ("M", "铃")):
        lines = reading(item, routes[side], side)
        if (
            not lines
            or [line["line_id"] for line in lines] != r["routes"].get(side)
            or any(not line["source_key"].startswith(f"Main_Chat_Chapter070_{number}_") for line in lines)
        ):
            return None
        if number in (807013012, 807013018, 807013021) and lines[0].get("speaker") != sibling:
            return None
        if number == 807013019 and [v.get("speaker") for v in lines[:2]] != ["雨果", "薇薇安"]:
            return None
    return dict(
        media=token, page=page, anchor=anchor, routes=r["routes"], mode="context_only" if clue else "manual_review"
    )


def _records(index, tasks, locations, routes, actions, entries):
    if not _chain(tasks):
        return []
    result = []
    for stop in _STOPS:
        row = dict(
            method="manual_review",
            step=stop.step,
            title=stop.title,
            targets=list(stop.targets),
            sources=[_GUIDE, _LOG],
        )
        if stop.scene:
            clue = stop.clue or f"perform:{stop.scene}" in tasks[stop.step]["context_only"]
            if not (scene := _scene(index, locations, routes, stop.scene, clue)):
                return []
            row["scene"] = scene
            if match := tasks[stop.step].get("departure"):
                if match["media"] != scene["media"] or match["following"] != tasks[stop.step]["next"]:
                    return []
                row["departure"] = match
            if stop.scene in _CHOICES:
                if not (choice := _branches(actions, stop.scene)):
                    return []
                row["actions"] = choice
        if stop.step == 4070113:
            row["optional"] = []
            for label, start, reply, tag in _OPTIONAL:
                scenes = [_scene(index, locations, routes, n, False) for n in (start, reply) if n]
                if not all(scenes):
                    return []
                row["optional"].append(dict(label=label, object=tag, scenes=scenes))
        if stop.step == 4070116:
            row["resume"] = tasks[stop.step]["resume"]
        if stop.episodes:
            row["replays"] = []
            for eid in stop.episodes:
                refs = [v for v in entries if v["chapter"] == _CHAPTER and v["episode"] == eid]
                gate = {12210707: 4070202, 12210708: 4070209}.get(eid, stop.step)
                if not refs or any(v["replay_gate"] != gate for v in refs):
                    return []
                row["replays"].append(dict(episode=eid, name=refs[0]["episode_name"], gate=gate))
        if stop.step in (4070116, 4070119):
            keys = (4070209, 4070210) if stop.step == 4070116 else (4070119,)
            row["commissions"] = [dict(step=k, **tasks[k]["commissions"][0]) for k in keys]
        result.append(row)
    if not all(_staging(index, side) for side in ("F", "M")):
        return []
    return result


def _page(index, records, routes, side):
    name, other = ("铃", "M") if side == "F" else ("哲", "F")
    original = f"Chapter070-{side}.md"

    def task(k, label):
        return f"[{label}]({original}#{task_anchor(k)})"

    def conversation(scene):
        item = index.media[scene["media"]]
        source = "主城线索" if scene["mode"] == "context_only" else "对照原文"
        body.extend(line_text(reading(item, routes[side], side), side=side))
        body.extend([f"[{source}]({scene['page']}-{side}.md#{scene['anchor']})", ""])

    body = [
        f"# 将眼泪与过往一同埋葬 下 · 从黑色小鸟到老师的礼物（{name}视角）",
        "",
        f"[目录](README.md) · [切换视角](Chapter070-review-{other}.md) · [整章回放]({original}) · [逐步核对](Chapter070-review.jsonl)",
        "",
        "从薇薇安追查监控录像带读起。主线按任务前后关系排列，默认沿继续出发的选择往下读。"
        "对白和任务由人工对照，尚未取得发起这些对话的直接调用。回放按解锁条件列在对应段落，实际播放点可能不同。",
        "",
        "[寻找小鸟](#review-4070113) · [赴宴](#review-4070123) · [雨果的视角](#review-4070116) · "
        "[兄妹出发](#review-4070118) · [称颂与空洞](#review-4070119) · [醒来](#review-4070120)",
        "",
    ]
    for s, row in zip(_STOPS, records, strict=True):
        body.extend([f'<a id="review-{s.step}"></a>', "", f"## {task(s.step, s.title)}", ""])
        if s.note:
            body.extend([s.note, ""])
        if "optional" in row:
            body.extend(
                [
                    "以下三种情况都可以跳过。两次拍错照片时，脚本分别显示不同的薇薇安。"
                    "对应的答话朝向同一个对象，是否会立即接话还无法确认。",
                    "",
                ]
            )
            for option in row["optional"]:
                body.extend([f"<details><summary>{option['label']}</summary>", ""])
                for scene in option["scenes"]:
                    conversation(scene)
                body.extend(["</details>", ""])
            body.extend(["### 小巷里的乌鸦", ""])
        if "scene" in row:
            conversation(row["scene"])
        if "actions" in row:
            yes, no = [v["when"] for v in row["actions"][side] if v["kind"] == "write"]
            effect = (
                "请求转场"
                if any(v["kind"] == "exit" for v in row["actions"][side])
                else "同意进入空洞"
                if s.step == 4070119
                else "同意赴宴"
            )
            body.extend(
                [f"> **继续**　{yes}，{effect}。", ">", f"> **暂缓**　{no}。本次不继续，准备好再往下读。", ""]
            )
        if "resume" in row:
            body.extend(
                [
                    f"主线要求雨果这边的任务完成。[从寻找伯顿开始读]({original}#{task_anchor(4070212)})，"
                    f"接着看{task(4070205, '寻找塞蕾娜')}和两场战斗。若已完成，可以直接[听雨果与莱卡恩交谈](#review-4070117)。",
                    "",
                    f"{task(4070206, '继续寻找塞蕾娜')}单独成段，不能确定它插在上述哪两步之间。",
                    "",
                ]
            )
        if "departure" in row:
            body.extend([f"[核对出发选择和下一步的会合对象](city-choices.md#departure-{s.step})", ""])
        if "commissions" in row:
            links = []
            for comm in row["commissions"]:
                k = comm["step"]
                _, _, battle, title = _PROGRESSION[k]
                links.append(f"[《{title}》]({original}#battle-{k}-{battle})")
            body.extend(["**委托中的对白与交互**　" + " → ".join(links), ""])
        if "replays" in row:
            links = [f"[《{r['name']}》]({original}#episode-{r['episode']})" for r in row["replays"]]
            body.extend(["**相关回放**　" + " · ".join(links), ""])
    body.extend(
        [
            "## 顺序核对",
            "",
            f"[GameWith 流程第 5 至 13 步]({_GUIDE})列出了找鸟、回录像店、雨果的行动、港口会合与回家休息的先后。"
            f"[实机记录第六段]({_LOG})在 00:29 标出港口会合，00:47 进入空洞寻找药剂，34:03 回到录像店醒来。"
            "对话内容、选项和发言人取自本地脚本。",
            "",
        ]
    )
    return "\n".join(body)


def epilogue_review(version, index, tasks, locations, routes, actions, entries):
    """Never modify the playback index, city assignments, or coverage totals."""
    if version != "3.4.0":
        return {}, []
    rows = _records(index, {r["step"]: r for r in tasks}, locations, routes, actions, entries)
    if not rows:
        return {}, []
    return {f"Chapter070-review-{s}.md": _page(index, rows, routes, s) for s in ("F", "M")}, rows
