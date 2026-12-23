"""Read Chapter070's cross-checked scenes without replacing the replay or confirmed calls."""

from __future__ import annotations

from .city_view import action_evidence, travel_note

TITLES = {
    4070101: "录像店 · 薇薇安的消息",
    4070125: "沙发小憩 · 梦醒时分",
    4070102: "六分街 · 门外的莱卡恩",
    4070103: "回到店里 · 听听薇薇安的意见",
    4070108: "回录像店 · 梳理牲鬼核心的线索",
    4070110: "芭莱大厦 · 薇薇安的往事",
    4070111: "录像店 · 去光映广场见薇薇安",
    4070113: "光映广场 · 找到联络用的黑色小鸟",
    4070210: "厄匹斯港 · 雨果与莱卡恩再会",
    4070118: "录像店 · 一起为雨果引路",
    4070120: "录像店 · 再谈老师的礼物",
    4070307: "游方闲客 · 回家谈起仪玄",
}

_LABELS = {
    "perform:807013001": "要约她见一面吗？",
    "perform:807013030": "等薇薇安来",
    "perform:807013002": "和街头少年交谈",
    "perform:807014002": "街边的争论",
    "perform:807013003": "询问争论中的两人",
    "perform:807014001": "莱卡恩在门外等候",
    "perform:807013004": "是否和市长合作",
    "ongoing:110701008": "薇薇安收到莱卡恩的消息",
    "perform:807013011": "和薇薇安确认出发",
    "perform:807014003": "薇薇安等待时的自语",
    "perform:807013012": "决定何时去广场",
    "perform:807013013": "抵达光映广场",
    "perform:807013014": "拍下乌鸦",
    "perform:807014005": "还没拍照时",
    "perform:807013026": "还没找到时再问薇薇安",
    "perform:807013024": "拍下小肥啾",
    "perform:807014006": "薇薇安看到了小肥啾",
    "perform:807013027": "拍到小肥啾后再问薇薇安",
    "perform:807013025": "拍下企鹅布",
    "perform:807014007": "鸽子聚集的地方",
    "perform:807013028": "拍到企鹅布后再问薇薇安",
    "ongoing:110701024": "雨果想起梦里的情景",
    "perform:807023010": "莱卡恩追问雨果的计划",
    "perform:807013018": "在店里确认出发",
    "perform:807013019": "在港口再次确认进入空洞",
    "perform:807013021": "上楼休息前",
    "perform:807033006": "从文玩店回来",
}

_NOTES = {
    4070101: "确认邀约后，兄妹才约定先休息一会。取消确认和选择晚些再约走同一条暂缓分支。",
    4070125: "先选择休息，转场旁白接到梦境。梦中的呼喊和醒后的谈话按回放顺序列出。",
    4070102: "先在六分街见面，谈话中途转到店内。街头闲谈可跳过，几组闲谈之间没有固定顺序。",
    4070103: "先开口的是另一位家人。薇薇安随后表明态度，两种回答都留在各自的选项下。",
    4070108: "先收到回店的提醒，再和家人、莱卡恩商议。是否出发进入空洞是下一步的选择。",
    4070110: "行动结束后先找薇薇安。她的讲述中穿插漫画，回到当下后才写到再次醒来。",
    4070111: "确认出发后，画面先回到薇薇安和丝琪的谈话，再接到广场会合。选择稍等或取消确认会暂缓出发。",
    4070113: "可以直接拍乌鸦。小肥啾和企鹅布都是拍错时的分支，先后不限，追问也可以跳过。",
    4070210: "雨果从梦境中醒来，和莱卡恩会合。第二段长谈按公开对白记录排在《何为意义》之后，是否必播尚未确认。",
    4070118: "去港口和进入空洞需要分别确认。第一次选好出发，到港口后仍能暂缓进入。",
    4070120: "《老师的礼物》之后，兄妹继续交谈。最后只有一个上楼休息的选项。",
    4070307: "这里已经进入《游方闲客》。在文玩店和仪玄告别后，回家把这次经历告诉家人。",
}

_ROLE = {
    "related": "对照对白",
    "arrival": "后一步会合",
    "replay": "相邻回放",
    "idle": "环境气泡",
    "optional_reply": "可选追问",
    "optional_photo": "拍错时的分支",
    "passerby": "路人闲谈",
    "lead_in": "行进对白",
    "reported": "公开记录中的后续对白",
}


def reverse_note(key, cue, detail):
    suffix = f" `{key}`" if detail else ""
    return f"主城顺读对照　{TITLES[key]}{suffix} · {_ROLE[cue['role']]}。未确认由本步直接调用。"


def sequence_note(view, location, token):
    """Describe the reading context without equating an adjacent window to an engine call."""
    result = []
    if location["kind"] not in {"review", "options"}:
        label = location["title"]
        if view.detail:
            label += "　" + "、".join(f"`{n}`" for n in location["steps"])
        if location.get("conditional"):
            label += "（条件触发）"
        result.extend([f"**顺读位置**　{label}", ""])
    if "same_text" in location:
        result.extend(["与同一次醒来的另一份过渡旁白同文，顺读只列一次。实际采用的脚本未定。", ""])
    if "also" in location:
        result.extend(["「继续寻找塞蕾娜」也会用到这句对白，独立任务的插入位置未定。", ""])
    hints = [
        f"{caption}　{location[k]}" for k, caption in (("previous", "上一段"), ("next", "下一段")) if k in location
    ]
    if hints:
        result.extend([" · ".join(hints), ""])
    if location["kind"] in {"scene", "walk"} and not location.get("same_text") and token != "perform:10700320":
        result.extend(["*相邻段落按剧情排列，不代表自动连播。*", ""])
    support = view.index.diagnostics["epilogue_sequence"].get("support", {})
    if token == "perform:10700320" and "pendant" in support:
        clue = support["pendant"]["later"]
        detail = f"（条件 `{clue['condition']}` 检查步骤 `{clue['quest']}` 完成）" if view.detail else ""
        result.extend([f"「{clue['name']}」的第二版说明要等雨果线完成后才解锁{detail}。具体发起这段演出的脚本尚未确认。", ""])
    return result


def _details(case):
    result = []
    if link := case.get("commission"):
        a, b = link["activation"], link["completion"]
        result.extend(
            [
                f"旅程 `{link['journey']}` 在 `{a['quest']}` 完成后开放（条件 `{a['condition']}`）。"
                f"步骤 `{link['step']}` 检查委托 `{link['mission']}` 完成（条件 `{b['condition']}`），"
                f"对应战斗 `{link['event']}`。",
                "",
            ]
        )
    for group in case.get("recordings", ()):
        result.extend(
            [
                f"回放 `{group['episode']}` 的解锁条件检查 `{group['unlock']}` 完成。"
                "解锁时机不能用来确定单段演出的启动时间。",
                "",
            ]
        )
    return result


def scene_heading(view, token):
    if token in _LABELS:
        return _LABELS[token]
    return view.label(token)


def option_groups(key, optional):
    """Non-exclusive alternatives. Keep each photo, its bubble and follow-up together."""
    if key == 4070113:
        return [
            ("还没找到", optional[:2]),
            ("小肥啾", optional[2:5]),
            ("企鹅布", optional[5:]),
        ]
    return [("交谈前的街头见闻" if key == 4070102 else "等候中的自语", optional)]


def _cue_text(view, cue):
    token = cue["media"]
    label = scene_heading(view, token)
    if view.detail and token not in label:
        label += f" `{token}`"
    result = [f"**{label}**", ""]
    if cue["role"] == "reported":
        result.extend(["*公开对白记录在这里接续这段交谈，尚未确认客户端的启动条件。*", ""])
    if view.detail:
        if pos := cue.get("placement"):
            pairs = "、".join(f"`{c['tag']}` 相距 {c['distance']:g}" for c in pos["comparisons"])
            result.extend(
                [
                    f"玩家站位 `{pos['player']}` 与{pairs}。这是配置坐标间的距离，触发半径未知。",
                    "",
                ]
            )
        if vis := cue.get("visibility"):
            if "source" in vis:
                result.extend(
                    [
                        f"`{vis['source']}` 显示薇薇安 `{vis['tag']}`，这段问话的视线指向同一对象。",
                        "",
                    ]
                )
            else:
                result.extend([f"显示薇薇安 `{vis['tag']}`，等她说完再隐藏该对象。", ""])
        if "show" in cue:
            hidden = "、".join(f"`{v}`" for v in cue["hide"])
            result.extend([f"切换交谈对象，显示 `{cue['show']}`，隐藏 {hidden}。", ""])
    result.extend(view.dialogue(token, label=None))
    if view.detail:
        result.extend(action_evidence(view, view.index.media[token], detail=True))
    return result


def route_dialogue(view, key, *, book=False):
    """Only expand targeted queries. Do not splice reviewed material into the replay track."""
    step = view.index.steps[key]
    case = step["city_reading"]
    result = []
    if not book:
        result.extend(["**主城顺读对照**　任务和对白由人工对照，未确认发起调用。", ""])
    result.extend([_NOTES[key], ""])
    if view.detail:
        result.extend(_details(case))
        if match := step.get("city_departure"):
            result.extend([travel_note(key, match, view.title, detail=True), ""])
    if optional := case.get("optional"):
        for title, cues in option_groups(key, optional):
            result.extend([f"<details><summary>可选 · {title}</summary>", ""])
            for cue in cues:
                result.extend(_cue_text(view, cue))
            result.extend(["</details>", ""])
    for cue in case["scenes"]:
        result.extend(_cue_text(view, cue))
    if case.get("level"):
        result.extend(
            [
                "**进入空洞后**　第一处工人交谈关闭后才会开放后续路径。"
                "第二处解救和《迟来的信任》分别由交互和进入范围触发，两者先后未定。",
                "",
            ]
        )
    return result
