"""Present independent paths without merging them into a chapter route."""

from __future__ import annotations

from collections import defaultdict
from html import escape

from zzz_story.clean import clean_text
from zzz_story.playback.detour_view import detour_text

_NOTES = {
    225020101: (
        "还要检查序章“查看音擎样品”。苏茜先请人找货，随后要完成《终极无敌隐藏款》，最后回店交货。"
        "两段苏茜对白分别谈到货物丢失和找回。"
    ),
    225030101: (
        "还要检查第一章幕间的“找到故障邦布，修好它”。开场里伊埃斯先提到白色的东西，一声巨响后家人提议出门。"
        "两个视角的脚本都在同一位置显示伊埃斯。修好邦布后要听喵吉长官介绍职责，这一步检查引导页面。"
    ),
    225040101: (
        "还要检查声望晋升试炼和等级 25。两段开场都在这一步的站位显示伊埃斯，一段等待牧羊人登门，"
        "另一段从录像带回忆往事，选用条件未知。与牧羊人交谈后直接去哨站，调查后先见六课再问考核结果。"
        "后面开启「战线肃清」检查引导组，不能据此认定已经通关。"
    ),
    225050101: (
        "另查声望晋升试炼和等级 35。店里接到电话，录音中蕾约人在哨站见面。"
        "到站遇见苍角问路的情境在问蕾之前。接下来两次找罗兰，中间隔着查看作战桌。"
    ),
    225060101: (
        "目标沿用“唱片箱”，两段脚本说的却是“信箱”。即便展示了同一张染着花香的卡片，也无法确认这里播放哪一段。"
        "最后一步登记《列车枢纽·外围》，完成条件还有另一种选择。"
    ),
    225070101: (
        "另查声望晋升试炼和等级 25。这里伊埃斯说安比刚离开，主角打算发消息。"
        "对照[间章的邀约](#history-4025206)，两边都先检查邀约首步，再检查整项委托。最后两步文字相同，"
        "只有前一步检查《安比的困扰》的进度。"
    ),
}


def reader_details(checks, span):
    groups = defaultdict(list)
    for r in checks.get("quest_consumers", ()):
        until = r.get("next_sample", {})
        groups[tuple(r["versions"]), r["field"], r["kind"], r["state"], r["expression"],
               r["same_current_read"], until.get("version"), until.get("status")].append(r)
    for (versions, field, kind, state, expr, same, version, status), rows in groups.items():
        label = "开启" if field == "activation" else "完成"
        names = "、".join(dict.fromkeys(str(r["reader"]) for r in rows))
        extra = "，当前索引也有相同读取" if same else ""
        if rows[0]["mixed"]:
            positions = "、".join(dict.fromkeys(str(r["ordinal"] + 1) for r in rows))
            extra += f"，混合表达式第 {positions} 项"
        if status:
            action = {"row_absent": "任务表中没有这条记录", "field_empty": "字段变为空白",
                      "retained": "条件配置改变，仍检查本步", "replaced": "改查其他条件"}[status]
            extra += f"。到 {version}，{action}"
        yield (f"- {span(versions)} 的任务 `{names}` 在{label}条件中检查本步，类型 {kind}，状态 {state}，"
               f"完整条件 `{expr}`{extra}。")


def _other_checks(source):
    coverage = source["reader_coverage"]
    last = coverage["latest"]
    stats = coverage["samples"][last]
    same = coverage["matching_current"]
    more = len(coverage["current_without_match"])
    return [
        '<a id="state-changes"></a>', "", "## 哪些任务改了前置", "",
        "### 牧羊人的两件委托", "",
        "**《安德鲁的乞求》**　查看牧羊人的委托私信 → 通过图形验证，启动通信网 → 向牧羊人回报。"
        "19 份任务表里这三步顺序一致，变化的是第一步何时开放。", "",
        "| 样本 | 入口检查 |", "| --- | --- |",
        "| 1.1 至 1.3 | [按自己的步调度过这一天](#history-10021142)，另查等级 25 |",
        "| 1.4 至 2.4 | [委托完成后和家人聊聊](#history-10021131) |",
        "| 2.5 至 3.2 | [搜救后的家人交谈](#history-10020280) 和《日遇一「善」》 |", "",
        "**《色彩斑斓的决斗》**　另一条“查看牧羊人的私信”曾检查[搜救委托](#history-10020266)，"
        "从 2.5 起改查[家人交谈](#history-10020280)。3.0 样本开始，目标仍写着查看私信，完成条件却已改为等级 1。"
        "没有找到这一步与《安德鲁的乞求》相连的任务指针。", "",
        "<details><summary>私信、时段和训练任务的版本依据</summary>", "",
        "- 《安德鲁的乞求》先查私信组 `9903` 状态 2，组内列出下一步和委托。"
        "回报组 `9904` 在 1.1 至 2.5 的开放条件与中间一步的完成条件相同，均检查委托 `10010008` 状态 3。"
        "最后一步检查回报组状态 2。",
        "- 涂鸦委托的私信组 `2005001` 登记了不同的任务。组本身的旧入口还有数值 999 的条件。"
        "从 2.6 样本起私信组表已无该条件列。三组私信都只核对登记和原文，未按配置行号拼接对话。",
        "- [度过安稳的一夜](#history-4025201) 另有一项没有目标文字的独立任务 `1303000810` 检查其状态 3，"
        "自身的完成条件一直为凌晨。两者没有直接的前后指针。",
        "- 3.0 样本中，29 项任务检查[牧羊人发来的信息](#history-10021183)。3.1 样本里仍有 13 项，"
        "另 16 项训练任务保留了记录，开启条件已清空。与此不同，[搜救回放](#history-10020266) "
        "`1100201` 从 2.5 样本起缺少对应任务行，回放目录仍保留。", "",
        f"历史表共有 {coverage['fields']} 个任务字段引用过 {coverage['steps']} 个正文外步骤。"
        f"{last} 样本有 {stats['occurrences']} 处读取，当前索引可逐项对上 {same} 处，另有 {more} 处未在该样本匹配。"
        "同一条件在不同位置重复出现时逐项保留。组合条件中的单项不一定单独生效。", "",
        "</details>", "",
    ]


def assignment_text(view, path, phone, *, search=False):
    order = [s["step"] for s in path["steps"]]
    scenes = dict(comparisons=path["comparisons"], shared=path.get("shared"))
    if path["root"] == 225050101:
        scenes = {"outpost": phone} if phone and phone["steps"] == order else {}
    return detour_text(view, order, path["progress"], scenes, search=search)


def detour_notes(view, source, title, phone):
    city = source["detour_city"]
    lines = [
        '<a id="independent"></a>', "", "## 六项独立委托", "",
        f"2.5 至 3.2 的 {len(city['versions'])} 份主城表中，六条路线各有自己的入口。"
        f"{city['steps']} 步中有 {city['targeted']} 步指明目标，共涉及 {city['objects']} 个对象。"
        f"{city['registrations']} 份对白的登记路径一致，尚未找到从这些任务直接播放它们的脚本。"
        "下方箭头只连接同一委托里的相邻目标。", "",
        " · ".join(f"[{r['name']}](#detour-{r['root']})" for r in source["detours"]), "",
    ]
    for path in source["detours"]:
        root, gate = path["root"], path["entry"]
        subject = gate["subject"]
        note = f"入口检查[{title(view, subject)}](#history-{subject})的状态 {gate['state']}。"
        if gate["kind"] == 3540:
            note += "这项条件类型为 3540，状态 4 的含义尚未核实。"
        lines.extend([f'<a id="detour-{root}"></a>', "", f"### {path['name']}", "", note + _NOTES[root], ""])
        if root == 225050101 and view.side == "M":
            lines.extend(["*开场第一句称呼哲，脚本也署名为哲。铃视角对应句署名伊埃斯，哲视角的发言人待核实。*", ""])
        goals = [escape(clean_text(s["target"], view.side).text) for s in path["steps"]]
        for start in range(0, len(goals), 5):
            prefix = f"**第 {start + 1} 步起**　" if len(goals) > 5 else ""
            lines.extend([prefix + " → ".join(goals[start:start + 5]), ""])
        lines.extend([" · ".join(f"[{c['title']}]({c['page']}-{view.side}.md#{c['anchor']})"
                                 for c in path["comparisons"]), "",
                      "<details><summary>逐步阅读目标、交谈与界面提示</summary>", ""])
        lines.extend("#" + line if line.startswith("### ") else line for line in assignment_text(view, path, phone))
        lines.extend(["</details>", "", "<details><summary>任务条件、对象与脚本位置</summary>", "",
                      f"- 查询父任务 `{path['parent']}`，入口步骤 `{root}`。"])
        if samples := path.get("cargo_samples"):
            lines.append(f"- 《终极无敌隐藏款》在 {len(samples['versions'])} 份任务表中都先找音擎、再携带音擎离开。"
                         f"其中 {len(samples['typed'])} 份还能核对地图上的战斗事件类型。"
                         "早期已有这项空洞委托，不能据此认定当时也从《遗失的玩具》进入。")
        for s in path["steps"]:
            parts = [f"`{s['step']}`"]
            for obj in s["objects"]:
                parts.append(f"对象 `{obj['tag']}`，站位 `{obj['position']}`")
            for key, name in (("activation", "开启"), ("completion", "完成")):
                if s[key]:
                    parts.append(f"{name} `{s[key]}`")
            if info := s.get("tutorial"):
                parts.append(f"引导 `{info['group']}` 对应 `{info['page']}`")
            lines.append("- " + "　".join(parts))
        for c in path["comparisons"]:
            side = c["routes"][view.side]
            if c["scope"] == "shared_objective":
                lines.append(f"- `{c['media']}` 对照 `{c['step']}` 与[幕间同目标](#history-{c['peer']})，"
                             f"核对原文 `{side['lines'][0]}` 至 `{side['lines'][-1]}`。")
                continue
            marker = f"，显示对象 `{side['show']}` 并设置站位 `{side['position']}`" if "show" in side else ""
            lines.append(f"- `{c['media']}` 对照 `{c['step']}`，必经对白节点 `{side['required']}`{marker}。")
        lines.extend(["", "</details>", ""])
    return [*lines, *_other_checks(source)]
