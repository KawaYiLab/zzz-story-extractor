"""A reading of the UI steps between first-season conversations."""

from __future__ import annotations

from html import escape

from zzz_story.clean import catalog_text
from zzz_story.playback.tutorials import _tip_text

_NAMES = {
    8: "改装店的养护维修", 18: "出发时选择邦布", 147: "邦布调频",
    28: "资质考核与队伍增援", 30: "调查点数与执照酬劳",
    71: "罗兰的区域巡防", 195: "特训方案", 196: "战备评估",
    53: "埃珐的主题调律", 285: "调律的另一套操作",
    73: "奥菲莉亚的恶名狩猎", 72: "莱娅的专业挑战室",
    141: "快捷手册与核心被动", 152: "代理人技能介绍",
    97: "影像档案架的代理人秘闻", 287: "旅程与提前解锁",
    80: "声望晋升", 54: "试装驱动盘", 202: "战线肃清", 146: "每周奖励", 69: "给安比发送邀约",
}
_NOTES = {
    8: "恩佐说会回店里等。早期连续两步都叫「进入改装店」，也都指向「涡轮」的同一扇门。"
       "第一步要求完成养护引导，第二步另查进度。店里有进店、开始改装、结束改装和离店的语音，"
       "还不能确定哪次操作完成第二步，也没有证据要求离店再进。另一套操作中，查看技能详情的提示连续出现三次。",
    18: "早期的邦布编队和邦布调频都在第二个进店目标完成后开放。两处入口相互独立。",
    28: "这组引导从考核界面转到编队界面，先选领队，再解释支援站点。两页「零号空洞编队」说明会检查这组引导，"
        "没有找到要求完成本组的任务。2.6 起说明页仍保留这一检查，引导登记却已缺失。",
    30: "早期的考核目标和酬劳引导都检查同一项训练。1.1 的执照酬劳后面还有悬赏委托的说明，"
        "先介绍特殊委托，再讲常规委托。1.2 起这段缩短，1.4 起任务不再要求完成这组引导。",
    71: "罗兰先解释异常区域和特殊补给，随后提出介绍任务详情。界面先列任务，再讲属性和特殊技巧，"
        "然后展示军方补给，最后提醒做好准备。另一段交谈以罗兰确认参与、将派发初期补给开场。",
    53: "埃珐邀请店长进店，后一次交谈说起调律结果和试装。1.1 和 1.2 的一套操作在「设定」与「确定」之间"
        "还有选择驱动盘的提示，另一套直接到「确定」。1.3 起，两套都按「设定」→「确定」→「调律」排列。"
        "2.5 的音像店说明接受五组引导中的任意一组，其中一组已查不到登记。另一处调律邀请使用了不同的站位，"
        "不能因此再排一次进店。",
    285: "2.5 新增的两步配置与三步配置共用页面和开放条件。两句提示与三步版的后两句相同，"
         "第一个按钮却指向「设定」。没有依据把两套操作连在一起。",
    73: "旧版有两个同名的哨站目标。第一个完成就满足界面开放条件，第二个之后才检查引导进度。"
        "奥菲莉亚介绍了狩猎目标，无法确定在哪一步开始交谈。2.5 以前先提示选择讨伐目标，再解释关键情报、"
        "每周专供奖励次数、额外任务和报酬。2.5 起少了开头的选择提示，结束标记从第二项移到第一项。",
    72: "旧版在查看宣传员私信后就满足界面开放条件，接着要去俱乐部，向莱娅了解专业挑战室时才检查引导进度。"
        "体验后的独白提到高维数据。这里与恶名狩猎共用页面，旧脚本先列出可挑战的对手，再请店长查看对手。"
        "2.5 起撤去这两条提示，直接介绍敌人信息、战斗情报、挑战奖励和难度。"
        "2.5 的开放条件改为完成另一项快捷手册目标。",
    141: "旧任务在体验专业挑战室后检查这组提示，重点是核心被动和强化材料。2.5 起移除登记。"
         "部分文字也用于代理人技能介绍，两项同名任务的条件不同。",
    152: "另一项快捷手册目标仍检查这组引导。2.5 起，三套操作都插入了原先用于介绍核心被动的提示，"
         "这一时期旧的核心被动引导已撤销登记。",
    97: "早期在 Fairy 推荐录像带后查看代理人秘闻。2.5 改查家人交谈完成，与旅程的开放条件相同。"
        "六个节点的提示次序保持不变，结束标记从末项移到了首项，后面的内容仍在脚本里。",
    287: "旅程介绍提前解锁与前情回顾。开放条件和代理人秘闻一致，两个页面没有先后指针。",
    80: "2.5 之前和之后，查看声望晋升的任务目标同名，完成条件却从原来的任务转到新的任务编号。"
        "早期先介绍晋升后的效果，再列要求。2.5 起增加进入个人信息的提示，改为先列要求、再介绍权益。",
    54: "兄妹聊到晋升奖励，随后任务检查试装引导。另一个同名目标没有沿用该条件。",
    146: "早期检查询问蕾的安排，1.4 起改查返回汇报，2.5 接受两个汇报入口中的任意一个。"
         "当前提示写的是悬赏积分，旧版还有调查点数和悬赏委托的说法。",
    202: "两条委托都能检查这组引导。它们共用同一份脚本，不能由此推断要重复观看。",
    69: "与家人商量后可以查看私信和联系人，再发消息约安比。2.5 与伊埃斯聊过也能满足开放条件。"
        "发出邀约这一步仍检查会面首个目标已开始，点击发消息本身不能证明已达到该状态。",
}
_RELATED = {
    10021182: (8,), 10021189: (71,), 10021190: (53, 285), 10021191: (73,), 10021186: (72,),
    10021112: (28, 30), 4025206: (69,), 10021163: (72,), 10020242: (73,),
    10021185: (54,), 10020187: (285,), 10021166: (152,),
}


def guide_links(key, checks):
    lines = []
    for title, groups in (
        ("任务检查的引导", [r["group"] for r in checks.get("guide_checks", ())]),
        ("读取本步状态的界面", [r["group"] for r in checks.get("guide_openings", ())]),
        ("相关界面与版本对照", _RELATED.get(key, ())),
    ):
        if groups:
            links = " · ".join(f"[{_NAMES[n]}](season-guides.md#interface-{n})" for n in dict.fromkeys(groups))
            lines.extend([f"{title}　{links}", ""])
    return lines


def _readings(group):
    """Deduplicate identical visible paths. Never change the indexed UI node order."""
    choices = {}
    for script in group["scripts"]:
        path = []
        for row in script["nodes"]:
            action = row["next_key"]
            label = action if action.startswith("NewBie_SubTips_") and "Common" not in action else None
            pair = row.get("source_key"), label
            if any(pair) and (not path or path[-1] != pair):
                path.append(pair)
        choices.setdefault(tuple(path), []).append(script["id"])
    return choices


def _node_changes(group, span):
    rows = []
    for slot, variants in enumerate(group.get("node_history", {}).values(), 1):
        if all(v["matches_current_nodes"] for v in variants):
            continue
        for v in variants:
            if not v["registered"]:
                continue
            ends = "、".join(str(i + 1) for i in v["end_positions"]) or "无"
            role = "检查本组进度" if v["required"] else "未查到任务要求"
            rows.append(f"| {span(v['versions'])} | {slot} | {v['node_count']} | {ends} | {role} |")
    if not rows:
        return []
    return [
        "<details><summary>对照各版引导脚本</summary>", "",
        "只列有版本差异且当时仍有登记的配置。位置从 1 开始，包含没有文字的操作。"
        "结束标记可能出现在中途，无法据此判定玩家会看到哪些后续提示。", "",
        "| 版本 | 第几套 | 节点数 | 结束标记位置 | 任务条件 |", "| --- | --- | --- | --- | --- |",
        *rows, "", "</details>", "",
    ]


def _detail(number, group, words, span, tasks):
    result = [f'<a id="interface-{number}"></a>', "", f"## {_NAMES[number]}", ""]
    if number in _NOTES:
        result.extend([_NOTES[number], ""])
    if not group["current"]:
        result.extend(["*当前客户端仍留有这份界面脚本，已查不到对应的引导登记。*", ""])
    result.extend(_node_changes(group, span))
    if words:
        for i, path in enumerate(_readings(group)):
            result.extend(["**另一套操作**" if i else "**当前版本的界面提示**", ""])
            for key, action in path:
                line = _tip_text(words[key], None, escape) if key else ""
                if action:
                    line += ("　" if line else "") + f"*{_tip_text(words[action], None, escape)}*"
                result.append(f"- {line}")
            result.append("")
    # A cue selected before and after a UI check must never displace the
    # task between them. A different entry is a separate path, even when
    # it has the same title. Display only complete tracks in this history.
    shown = set()
    for row in group["paths"]:
        chain = row["steps"] + row["following"]
        if not all(k in tasks for k in chain):
            continue
        labels = [_label(tasks[k]) for k in chain]
        links = []
        for i, (key, label) in enumerate(zip(chain, labels, strict=True)):
            if labels.count(label) > 1:
                label += f"（同名目标 {labels[:i + 1].count(label)}）"
            links.append(_task(label, key))
        result.extend([f"**{span(row['versions'])} 的任务顺序**　" + " → ".join(links), ""])
        shown.update(chain)
    other = [row["step"] for row in group["dialogue"]]
    other.extend(k for row in group["openings"] for _, k, kind in row["states"] if kind == 5)
    links = [_task(_label(tasks[k]), k) for k in dict.fromkeys(other) if k in tasks and k not in shown]
    if links:
        result.extend(["**相关目标**　" + " · ".join(links), ""])
    if group["differences"]:
        changed = [v for row in group["differences"] for v in row["versions"]]
        result.extend([f"*{'、'.join(changed)} 的提示有异文或缺项。上文按当前版本整理。*", ""])
    return result


def _label(raw):
    return escape(catalog_text(raw)).replace("[", "［").replace("]", "］").replace("\n", " ")


def _task(label, key):
    links = " / ".join(f"[{name}](season-history-{side}.md#history-{key})" for name, side in (("铃", "F"), ("哲", "M")))
    return f"{label}（{links}）"


def _defense(desk, tasks):
    links = " / ".join(f"[{name}](season-history-{side}.md#detour-225050101)"
                       for name, side in (("铃", "F"), ("哲", "M")))
    return [
        '<a id="defense-desk"></a>', "", "## 式舆防卫战的作战桌", "",
        "**旧任务顺序**　" + " → ".join(_task(_label(tasks[k]), k) for k in desk["steps"]), "",
        "第一次找罗兰时，他用失控的卡车解释防卫军的职责。无论追问式舆和调查员的任务，还是直接说没有疑问，"
        "罗兰都会提到可靠的外援。对应的转场文字写到苍角出声报到。另一段交谈里，罗兰感谢她前来支援，"
        "苍角却关心食堂能不能提前开门。这几段内容能接上，实际触发点还没有查明。", "",
        "接下来去作战桌查看详情，再回去找罗兰确认。和这一步共用条件的「式舆防卫战」说明介绍了稳定节点和剧变节点。"
        "另有一份同名说明，配套视频不同。仅凭任务进度无法确认玩家看过哪段视频。", "",
        "1.1 至 2.4 的部分式舆成就还会检查作战桌步骤是否完成。2.5 样本中，同一栏改查任一路线的首次罗兰交谈。"
        "成就本身另有达成条件。2.6 起缺少这列，后续要求不明。", "",
        f"**2.5 新增的独立委托**（{links}）　抵达哨站时有一段苍角问路的对白，随后才去找蕾和罗兰。"
        "这条路线也要先问罗兰、查看作战桌、再找罗兰。两条路线中的任意一次首次交谈都能满足作战桌的传送条件。", "",
    ]


def guide_page(records, span):
    guide = records[0]["guide_scripts"]
    tasks = {row["step"]: row["target"] for row in records if row["record_type"] == "task"}
    groups = guide["groups"]
    lines = [
        "# 第一季 · 对话之间的界面操作", "",
        "[总目录](README.md) · [铃的任务顺序](season-history-F.md) · [哲的任务顺序](season-history-M.md) · "
        "[逐版本依据](season-history.jsonl)", "",
        "打开某个页面和完成一项任务是两件事。下表列出旧任务明确要求的引导和前后情节。"
        "版本对照按各版脚本的节点排列。下文展开的完整提示来自当前版本，任务条件无法证明每项操作都已执行。", "",
        "| 环节 | 前后情节与界面提示 |", "| --- | --- |",
        f"| 改装店 | {_task('恩佐邀约', 10020045)} → [养护维修](#interface-8) → {_task('后一个进店目标', 10020102)} |",
        f"| 斯科特哨站 | {_task('罗兰介绍任务', 10020190)} → [查看巡防详情](#interface-71) → {_task('询问补给', 10020185)} |",
        f"| 吟游唱针 | {_task('埃珐检查材料', 10020186)} → [选择调律](#interface-53) → {_task('询问结果', 10020188)} |",
        f"| 恶名狩猎 | {_task('去哨站', 10020237)} → {_task('同名目标与奥菲莉亚的对白', 10020242)} → "
        f"[查看行动详情](#interface-73) → {_task('准备回家', 10021134)} |",
        f"| 募新俱乐部 | {_task('查看私信', 10021162)} → {_task('前往俱乐部', 10021163)} → "
        f"{_task('莱娅介绍', 10021164)}与[专业挑战室](#interface-72) → "
        f"{_task('体验后', 10021165)} → [核心被动](#interface-141) |",
        f"| 早期考核 | {_task('使用作战电脑', 10021112)} → [查看调查酬劳](#interface-30) → {_task('与对空六课交谈', 10021113)} |",
        "", "前五行对应 1.1 至 2.4 的旧任务，早期考核对应 1.1 至 1.3。箭头只表示任务顺序。"
        "对白与目标按内容对照，界面提示不标为角色台词。"
        "关联配置分别列出，连续相同的文字在阅读时仅展示一次。", "",
        "**其他提示**　[式舆防卫战](#defense-desk) · [邀约安比](#interface-69) · [秘闻和旅程](#interface-97) · "
        "[声望晋升](#interface-80) · [试装驱动盘](#interface-54) · [战线肃清](#interface-202)", "",
    ]
    if not guide["text"]:
        lines.extend(["*本包未保存这些界面提示的完整原文。下列内容只列对照说明和配置依据。*", ""])
    lines.extend(_defense(records[0]["store_checks"]["desk"], tasks))
    for n in _NAMES:
        lines.extend(_detail(n, groups[n], guide["text"], span, tasks))
    return "\n".join(lines).rstrip() + "\n"
