"""Cross-check the city epilogue without converting a comparison into a call."""

from __future__ import annotations

from dataclasses import dataclass

from scripts.epilogue_review import _GUIDE, _linear
from zzz_story.playback.legacy_city import _reachable
from zzz_story.playback.preview import line_text
from zzz_story.playback.reading_links import task_anchor
from zzz_story.playback.voice import reading


@dataclass(frozen=True)
class Part:
    key: int
    title: str
    targets: tuple[int, ...]
    scenes: tuple[str, ...]


_PARTS = (
    Part(4070301, "录像店 · 不速之客", (600703001, 600703002), ("perform:807033001",)),
    Part(4070302, "报刊亭 · 仪玄来访", (600703003,), ("perform:10700400",)),
    Part(4070308, "回到店里 · 一起去取东西", (600703019,), ("perform:807033002",)),
    Part(4070303, "光映广场 · 卜卦与阿环的求助", (600703004,), ("perform:10700410", "perform:807033003")),
    Part(4070304, "帮奇奇修好网络模块", (600703010,), ("perform:807033004", "perform:807033005")),
    Part(4070306, "文玩店 · 来日方长", (600703017,), ("ongoing:110701041", "perform:10700420")),
    Part(4070307, "回家谈起仪玄的邀请", (600703014, 600703015), ("perform:807033006",)),
)
_REVIEW = {"perform:807033005", "perform:807033006"}


def _parallel(task):
    """The two calls fork after NPC creation. Neither callback starts the other."""
    paths = task.get("city_scripts", [])
    if len(paths) != 1:
        return False
    flow = paths[0]
    if (
        not flow.get("completion_matches")
        or flow.get("condition") != 1303110017
        or flow["graph"] != 407031
        or flow["hall"] != 407031
        or flow["order"] != "unordered"
        or flow["precedes"]
        or len(flow["calls"]) != 2
    ):
        return False
    calls = {v["node"]: v for v in flow["calls"]}
    if set(calls) != {8, 14}:
        return False
    talk, shop = calls[8], calls[14]
    return (
        talk.get("calls") == ["ongoing:110701041"]
        and shop.get("calls") == ["perform:10700420"]
        and talk.get("parallel") == dict(fork=9, arm="Then_0", separate=[14])
        and shop.get("parallel") == dict(fork=9, arm="Then_1", separate=[8])
        and talk.get("staging")
        == shop.get("staging")
        == [dict(node=4, kind="CreateMainCityNpc", port="OnEntityReady", npc=31371)]
        and shop.get("approaches")
        == [
            [
                dict(
                    node=3,
                    port="OnTrigger",
                    type="range",
                    npc=31371,
                    point="Main_Chapter070_FortuneSquare_NPCPos_600703013",
                    radius=6.0,
                )
            ]
        ]
        and shop.get("script_exit") == dict(node=2, port="OnFinishChat")
    )


def _repair(index, actions):
    games = [a for a in actions if a["media"] == "perform:807033004" and a["kind"] == "game"]
    if len(games) != 2 or {g["side"] for g in games} != {"F", "M"}:
        return False
    for g in games:
        if (
            g["game"] != 1001073
            or g["npc"] != 600703010
            or g["at"] != [3, 6]
            or g["conditional"] is not False
            or g.get("writes") != [dict(at=[4, 0], value=1), dict(at=[5, 0], value=0)]
        ):
            return False
        item = index.media[g["media"]]
        proof = item["dialogue"][item["assets"][g["side"]]]
        if proof.get("city_marks") != [[4, 1, "hide", 600703010], [4, 1, "show", 600703018]] or proof["sections"][
            3
        ][6] != {"ui": [[4, 0], [5, 0]]}:
            return False
        reply = index.media["perform:807033005"]
        _, always = _reachable(reply["dialogue"][reply["assets"][g["side"]]], g["side"])
        if ("position", "Main_Chapter070_FortuneSquare_PlayerPos_DLC_B040_InDialog_1") not in always:
            return False
    return True


def _scene(index, task, token, locations, routes):
    item = index.media.get(token)
    if not item:
        return None
    if token in task["script_lines"]:
        ref = dict(
            mode="script", page="Chapter070", anchor=task_anchor(task["step"]), routes=task["script_lines"][token]
        )
    else:
        if token not in locations:
            return None
        chapter, page, anchor, entry = locations[token]
        if chapter != "Chapter070":
            return None
        if token in _REVIEW:
            if page != "Chapter070-unplaced" or not item.get("dialogue"):
                return None
            mode = "manual_review"
        else:
            if page != "Chapter070" or token not in task["context_only"]:
                return None
            mode = "context_only"
            if item["kind"] == "GalGame":
                expected = "gal_visit" if task["step"] == 4070302 else "gal_crowd"
                if not any(
                    a["action"] == expected
                    for s in entry["sources"]
                    if s["step"] == task["step"]
                    for a in s["actions"]
                ):
                    return None
        ref = dict(mode=mode, page=page, anchor=anchor, routes=entry["routes"])
    for side in ("F", "M"):
        lines = reading(item, routes[side], side)
        if not lines or [v["line_id"] for v in lines] != ref["routes"].get(side):
            return None
        if token == "perform:807033005":
            if (
                lines[0].get("speaker") != ("哲" if side == "M" else "铃")
                or "修复成功" not in lines[0]["text"]
                or lines[1].get("speaker") != "奇奇"
            ):
                return None
        if token == "perform:807033006" and (
            lines[0].get("speaker") != ("铃" if side == "M" else "哲")
            or not any("仪玄" in r["text"] for r in lines)
        ):
            return None
    return dict(media=token, **ref)


def _page(index, records, routes, side):
    name, other = ("铃", "M") if side == "F" else ("哲", "F")
    page = [
        f"# 悠然插曲 · 游方闲客（{name}视角）",
        "",
        f"[读本目录](README.md) · [切换视角](Chapter070-visit-{other}.md) · [回到尾声](Chapter070-review-{side}.md) · [核对索引](Chapter070-visit.jsonl)",
        "",
        "仪玄来访，先谈起兄妹的能力，随后邀店长去光映广场取东西。途中，阿环请他们帮忙看看无法联网的奇奇。",
        "",
        "[报刊亭](#visit-4070302) · [光映广场](#visit-4070303) · [修好奇奇](#visit-4070304) · [文玩店](#visit-4070306) · [回家](#visit-4070307)",
        "",
        "任务先后取自任务表。文玩店有直接调用，其他对白依据场景线索或人工对照补读。"
        "登场背景只说明画面，不能证明玩家已移动。",
        "",
    ]
    for row in records:
        key = row["step"]
        page.extend(
            [f'<a id="visit-{key}"></a>', "", f"## [{row['title']}](Chapter070-{side}.md#{task_anchor(key)})", ""]
        )
        if key == 4070303:
            page.extend(
                [
                    "先读市民请仪玄卜卦的对话，再读阿环来求助。后者开场时，前面两位市民的场景对象被隐藏。"
                    "两段之间的调用仍待核实。",
                    "",
                ]
            )
        elif key == 4070304:
            page.extend(
                [
                    "两个任务都指向同一只邦布。这里沿有前后依赖的「帮帮邦布」阅读，"
                    f"[另一项独立记录](Chapter070-{side}.md#{task_anchor(4070305)})没有可核实的插入位置。",
                    "",
                ]
            )
        elif key == 4070306:
            page.extend(["仪玄就绪后，行进对白和到店判断分别启动。脚本没有要求先听完行进对白才进店。", ""])
        for scene in row["scenes"]:
            token = scene["media"]
            if token == "perform:807033003":
                page.extend(["### 阿环来求助", ""])
            if token == "perform:807033005":
                page.extend(
                    [
                        "### 仅在修复成功后补读",
                        "",
                        "完成小游戏时，脚本隐藏故障对象并显示另一个对象。未完成时不执行这次替换。"
                        "下段从修复成功开始，具体接话方式待核实。",
                        "",
                    ]
                )
            if key == 4070306:
                page.extend(
                    ["### 路上的交谈" if token.startswith("ongoing:") else "### 主角和仪玄都走到店前时", ""]
                )
            item = index.media[token]
            page.extend(
                line_text(reading(item, routes[side], side), side=side, staging=token == "perform:10700400")
            )
            label = {"script": "直接调用", "context_only": "场景线索", "manual_review": "人工对照"}[scene["mode"]]
            page.extend([f"[{label} · 原文]({scene['page']}-{side}.md#{scene['anchor']})", ""])
    page.extend(
        [
            "## 阅读依据",
            "",
            f"[GameWith 的尾声流程]({_GUIDE})列出报刊亭、光映广场、修理邦布、文玩店和回家的先后。"
            "这里分别按两位主角的原始脚本展开。仅凭剧情相接的内容不会写进任务调用。",
            "",
        ]
    )
    return "\n".join(page)


def visit_review(version, index, tasks, locations, routes, actions):
    if version != "3.4.0":
        return {}, []
    steps = {r["step"]: r for r in tasks}
    if (
        not _linear(steps, [v.key for v in _PARTS], 40703)
        or not _parallel(steps[4070306])
        or steps.get(4070305, {}).get("city_targets") != [600703010]
        or steps[4070305].get("city_path", {}).get("previous") != []
        or steps[4070305].get("city_path", {}).get("next") != []
        or not _repair(index, actions)
    ):
        return {}, []
    records = []
    for part in _PARTS:
        row = steps[part.key]
        if row.get("city_targets") != list(part.targets):
            return {}, []
        scenes = [_scene(index, row, t, locations, routes) for t in part.scenes]
        if not all(scenes):
            return {}, []
        rec = dict(step=part.key, title=part.title, method="manual_review", scenes=scenes, sources=[_GUIDE])
        if part.key == 4070304:
            rec["repair"] = dict(
                game=1001073,
                shared_steps=[4070304, 4070305],
                success_only=scenes[1]["media"],
                hide=600703010,
                show=600703018,
            )
        elif part.key == 4070306:
            rec["parallel"] = row["city_scripts"][0]
        records.append(rec)
    return {f"Chapter070-visit-{s}.md": _page(index, records, routes, s) for s in ("F", "M")}, records
