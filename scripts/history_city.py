"""Reader-facing distinctions between clocks, object gates and chapter steps."""

from __future__ import annotations

from collections import defaultdict
from html import escape

from scripts.branch_city_history import NIGHTS, SCHEDULE


def _original(view, r, label):
    return f"[{label}]({r['page']}-{view.side}.md#{r['anchor']})"


def _level(data):
    label = f"{data['level']} 级"
    if data["observations"] is not None:
        label += f"，{data['observations']} 份观测数据"
    return label


def _garage_notes(garage, view, track, span):
    rows = [
        "", '<a id="garage-order"></a>', "", "### 为什么有两次“进入改装店”", "",
        "两步都指向「涡轮」的同一扇门。早期第一个目标检查[养护引导](season-guides.md#interface-8)，"
        "第二个目标完成后，选择邦布和邦布调频才满足各自的开放条件。"
        "两套养护操作都以技能说明面板收尾，没有证据表明玩家要离店再进。", "",
        "| 任务表样本 | 从入口到回家 |", "| --- | --- |",
    ]
    for item in garage["paths"]:
        keys = item["steps"]
        parts = [track(view, keys[:-3]), "[进店目标一](#history-10020073)", "[进店目标二](#history-10020102)",
                 track(view, keys[-1:])]
        rows.append(f"| {span(item['versions'])} | {' → '.join(parts)} |")
    rows.extend([
        "", "2.5 起，原来的[恩佐邀约](#history-10020045)没有后继。另一个同名目标接到两步进店提示，"
        "两步都改查等级 1。改装店传送点则改查首次晋升，和这两步各自的完成条件不同。", "",
        "恩佐的两套邀约开头不同，每个视角各有 16 行相同的台词或选项。"
        "其中一套在末尾请求转场，却没有指定落点。另有两处以任务编号命名的落点，"
        "店门口的未启用，回家的已启用，尚未查到谁请求了这两次转场。", "",
        "<details><summary>对照旅程中的邦布与代理人秘闻</summary>", "",
    ])
    for path in garage["journey"]:
        names = {1010311: "战斗邦布与邦布频段", 1010312: "代理人秘闻"}
        rows.append(f"- {span(path['versions'])}　{' → '.join(names[k] for k in path['nodes'])}")
    return [
        *rows, "", "早期两个旅程节点都要求完成营救狡兔屋的目标，另分别检查第二个进店目标和 Fairy 推荐录像带的进度。"
        "2.5 起，秘闻仍查营救目标，另一项改查[搜救后的家人交谈](#history-10020280)。"
        "邦布改查等级 20 和首次晋升。这里的先后只适用于旅程列表。", "", "</details>", "",
    ]


def _event_comparison(view, source):
    """Compare registrations, never use their position as chronology."""
    matches = source.get("current_time_events", {}).get("matches", {})
    if not matches:
        return
    if NIGHTS.keys() <= matches.keys():
        yield "当前客户端的八条事件仍与 2.5 的两项条件和配置号相符。"
        groups = defaultdict(set)
        for key, pools in matches.items():
            for row in pools:
                groups[row["pool"], row["group"], row["slot"]].add(key)
        for (pool, group, slot), keys in groups.items():
            if (len(keys & NIGHTS.keys()) == 7 and 3001027 in keys and not matches[3001023]
                    and view.index.steps[10021132]["city_path"]["next"] == [10020282]):
                yield (f"列表 `{pool}`（组 `{group}`，第 {slot} 栏）收录其中七条，另有一条检查正文的"
                       "“先回卧室休息一下”。“去沙发那休息”对应的 `3001023` 未在两栏列表中找到。"
                       "同属一个列表不能证明播放顺序。")
    if {*SCHEDULE, 3001026} <= matches.keys():
        yield ("**等候第三台机器的消息**　白祇重工把两台机器送去检修后，兄妹等本确认第三台机器的位置。"
               "“查看日程”没有直接前后连接。五条时间事件分别检查这一步已完成和“联系本”进行中。")
        yield ("还有一条事件曾同时检查[委托完成后的交谈](#history-10021131)和“联系本”。"
               "2.5 和当前客户端的第二项改查等级 1。联系本之前的直接目标仍是询问白祇重工的消息。")


def city_notes(view, source, track, span):
    links = {
        10021178: ("深夜敲门与零号空洞考核", "arc-outpost"),
        10021179: ("回家后去沙发休息", "history-10020151"),
        10021151: ("失眠与影像档案架", "arc-tapes"),
        10021163: ("专业挑战室", "arc-training"),
        10021149: ("式舆防卫战", "arc-defense"),
        10021150: ("唱片箱与拉力委托", "arc-card"),
        10020190: ("罗兰介绍巡防与调律", "arc-tuning"),
        10021136: ("休息后去见奥菲莉亚", "arc-hunt"),
        10021143: ("谈起芮恩", "history-10020270"),
        10021145: ("约好说过晚安就休息", "history-10020272"),
    }
    lines = [
        '<a id="night-order"></a>', "", "## 几次“夜深了，回去吧”分别发生了什么", "",
        "从下一步去沙发休息的理由，可以分辨五段回家交谈。两个主角视角都核对了从开场到晚安的必经台词。"
        "同一个时间事件还会检查另一段任务的进度，下面把能互相对照的片段放在一起。", "",
        "**建议对读顺序**　适用于 1.1 至 2.4 样本。每组内的片段靠时间事件关联，片段之间缺少直接任务连接。", "",
    ]
    for group in source["night_paths"]:
        name = {100301001: "第一章幕间", 100302000: "第二章", 100302001: "第二章幕间"}[group["parent"]]
        labels = [f"[{links[k][0]}](#{links[k][1]})" for k in group["starts"]]
        lines.extend([f"**{name}**　" + " › ".join(labels), ""])
    lines.extend([
        "第二章幕间里，罗兰说奥菲莉亚明天到岗，随后提到埃珐。调律结束后带着唱片回家，"
        "另一段独白改说奥菲莉亚从今天开始驻站。中间隔着休息的读法与两段原文相符。", "",
        "| 交谈中的线索 | 回家交谈与后续目标 |", "| --- | --- |",
    ])
    by_start = {x["step"]: x for x in source["time_controls"]}
    for key, clue in ((10021149, "收到尾款，这个月就轻松多了"), (10021150, "盼着找到第三台机器，结清尾款"),
                      (10021136, "妮可忙于诉讼，趁现在享受悠闲生活"), (10021143, "等妮可帮忙引见芮恩"),
                      (10021145, "家人提醒说完晚安就要休息")):
        lines.append(f"| {clue} | {track(view, by_start[key]['prefix'][1:])} |")
    lines.extend([
        "", "**四段待定位的沙发选项**　" + " · ".join(
            _original(view, row, label) for row, label in zip(source["sofa_comparisons"],
                ("沙发凹陷", "沙发在说话", "甜蜜的惩罚", "格外柔软"), strict=True)
        ), "",
        "四段里都能选择暂不休息。确认休息后有三段请求同一转场，另一段另有转场，均未启用指定落点。"
        "无法把它们逐一分给同名的休息目标。另有一段[休息选项](#history-10020247)在旧版启用了次日唱片箱附近的落点。", "",
        "<details><summary>八组凌晨目标与时间事件的两项条件</summary>", "",
        "箭头只连接同一任务段内的前后目标。两项检查来自同一个时间事件的不同字段，"
        "不能由它们断定脚本先后或触发方式。", "",
        "| 时间事件 | 第一项检查 | 第二项检查 | 连续任务 |", "| --- | --- | --- | --- |",
    ])
    for group in source["night_paths"]:
        for k in group["starts"]:
            if k not in by_start:
                continue
            row = by_start[k]
            e = row["event"]
            first = (f"[查看声望晋升信息](Chapter01-{view.side}.md#step-10020147)" if e["first"] == 10020147
                     else track(view, [e["first"]]))
            second = track(view, [e["second"]])
            lines.append(f"| `{e['id']}` | {first}，状态 {e['first_state']} | {second}，状态 {e['second_state']} "
                         f"| {track(view, row['prefix'])} |")
    lines.extend([
        "", "八个“按自己的步调度过这一天”在早期都检查凌晨。前七组时间事件的第二个字段检查回家或交谈，"
        "最后一组检查已经到了说完晚安去沙发休息这一步的状态 3。2.5 将八个时段条件和事件第二项都换成等级 1，"
        "2.6 至 3.2 的文本导出仍有事件编号，缺少旧条件列。", "",
        *(line for note in _event_comparison(view, source) for line in (note, "")),
        "平台的幕间清单把进入改装店排在回二楼卧室之前。旧任务表的连续连接却先到卧室，再去哨站，最后才进店。"
        "因此清单只用于确认这些步骤在同一组。", "",
        "</details>", "",
        '<a id="city-entries"></a>', "", "## 改装店、哨站与音像店的入口", "",
        "2.5 的五个新入口保留原有目标、说明和显示文字键，后续任务改接新入口。旧目标仍在表里，各自的下一步已断开。"
        "下表的链接分别指向旧目标和新目标。", "",
        "| 地点或事件 | 原有入口 | 2.5 入口 | 入口后接到 |", "| --- | --- | --- | --- |",
    ])
    places = ("改装店「涡轮」", "区域巡防", "音像店调律", "恶名狩猎", "专业挑战室")
    for label, row in zip(places, source["changed_entries"], strict=True):
        new = row["replacement"]
        lines.append(f"| {label} | [原目标](#history-{row['original']}) | [新目标](#history-{new}) "
                     f"| {track(view, row['following'])} |")
    lines.extend(_garage_notes(source["store_checks"]["stores"]["garage_route"], view, track, span))
    lines.extend([
        "### 其他入口的变化", "",
        "早期样本把区域巡防称作“定期清剿”。2.4 和 2.5 的目标、罗兰的介绍以及拿材料去调律的说明都采用“区域巡防”。"
        "另有[从协会领到镀剂的对白](#history-10020185)，站位名称里写着相同的步骤号，但人物和场所都不同。", "",
        "旧版改装店、罗兰、音像店、奥菲莉亚的默认对象和引导组各自检查相同的前置状态。"
        "2.5 都改查首次晋升委托，罗兰和音像店还查等级 21，奥菲莉亚还查 25。"
        "2.6 起不再从缺列的样本推断这些条件。", "",
        "**查看家庭活动日程**　" + track(view, [10020167]) + " 和 " + track(view, [10020168])
        + " 的文字及对象相同，都没有前后指针。只有前者找到带本步编号的启用落点。"
        "可对照" + _original(view, source["daily_comparisons"][0], "零花钱的约定") + "和"
        + _original(view, source["daily_comparisons"][1], "每日便签的提醒") + "，无法确定各自调用哪段。", "",
        '<a id="rank-steps"></a>', "", "## 两次晋升前，旧主城任务分别查什么", "",
        "| 样本 | 首次晋升前的四个目标 | 第二次晋升前的四个目标 |", "| --- | --- | --- |",
    ])
    for row in source["rank_stages"]:
        lines.append(f"| {span(row['versions'])} | {_level(row['first'])} | {_level(row['second'])} |")
    lines.extend([
        "", "这是旧目标的完成条件。独立委托[《绳之道Ⅱ》](#history-10020307)在 1.4 至 1.7 仍查 30 级和 90 份观测数据，"
        "与旧目标的 27 级不同。2.5 旧目标里的等级 1 不能当成试炼的实际要求。", "",
        "首次晋升的两项前置曾指向[晋升试炼](#history-10020243)。2.5 改指向[查看牧羊人的信息](#history-10021183)，"
        "试炼另有一条连续的路线。", "",
        track(view, [10021193, 10021192, 10021184, 10020243, 10021173, 10021174]), "",
        f"两版都提到查看账号。早期[讨论如何准备](Chapter01-route-{view.side}.md#route-10020149)时，"
        "兄妹还在商量收集观测数据。2.5 起，"
        f"[试炼前后的交谈](season-branches-{view.side}.md#branch-10021193)分别对应查看规则和试装驱动盘。", "",
        "[打听灰帽衫少女](#history-10020155)与[影像回顾后的同名目标](#history-10020177)没有互相连接。"
        "两次“了解驱动盘”也不同，[一项检查引导](#history-10021174)，[另一项](#history-10021185)指向搜救后同一段家人交谈。", "",
        "<details><summary>报刊亭的进度对照</summary>", "",
        "下面两项是同一篇新闻中出现的状态检查。新闻提供剧情背景，不证明玩家实际阅读过它。", "",
    ])
    for row in source["news_pairs"]:
        for item in row["variants"]:
            _, first, left = item["first"]
            _, second, right = item["second"]
            lines.append(f"- {span(item['versions'])}　{escape(row['heading'])}　`{first}` 状态 {left}，"
                         f"`{second}` 状态 {right}。")
    return [*lines, "", "</details>", ""]


def city_details(checks, span):
    sources = {"time_events": "时间事件", "newspapers": "报刊亭", "defaults": "默认对象", "tutorials": "引导组"}
    fields = {"first": "第一项", "second": "第二项", "condition": "入口"}
    entries = defaultdict(list)
    for r in checks.get("city_conditions", ()):
        entries[tuple(r["versions"]), r["source"], r["field"], r["state"], r["expression"]].append(str(r["reader"]))
    for (versions, src, field, state, expr), keys in entries.items():
        yield (f"- {span(versions)} 的{sources[src]} `{'、'.join(keys)}` {fields[field]}检查本步状态 {state}，"
               f"完整条件 `{expr}`。")
    if platform := checks.get("platform_reference"):
        yield f"- 平台清单 `{platform['group']}` 含本步。仅核对归组。"


def city_summary(key, checks, view):
    lines = []
    if row := checks.get("evening"):
        terms = "、".join(f"“{word}”" for word in row["phrases"])
        lines.extend([f"下一步的[休息说明](#history-{row['rest']})也提到{terms}。"
                      "两个视角都能核实这段谈话会以晚安收尾。", ""])
    if row := checks.get("rest_after"):
        lines.extend([f"[回看睡前交谈](#history-{row['step']}) · [区分五个夜晚和沙发选项](#night-order)", ""])
    elif checks.get("time_paths") or checks.get("paired_nights"):
        lines.extend(["[对照同一时间事件检查的其他任务](#night-order)", ""])
    if "changed_entry" in checks or "daily_alternative" in checks:
        lines.extend(["[核对新旧入口和同名目标](#city-entries)", ""])
    if checks.get("changed_entry") == 10021189:
        lines.extend([
            "**罗兰对白对照**　[罗兰谈补给](#history-10020185)时说奥菲莉亚明天到岗，"
            "[准备去哨站的独白](#history-10020237)则说是今天。两段的触发时机待核实。", "",
        ])
    if "rank_check" in checks or key in (10020155, 10020177, 10021183, 10021185):
        lines.extend(["[对照声望要求和晋升路线](#rank-steps)", ""])
    if checks.get("interface", {}).get("topic") == "defense":
        if key == 10021140:
            lines.extend(["[问过罗兰](#history-10021139)后在作战桌查看详情，再[向他确认](#history-10021141)。"
                          "这一步和介绍稳定节点、剧变节点的说明共用条件。"
                          "2.5 起，[独立委托](#detour-225050101)的进度也能开放作战桌入口。", ""])
        lines.extend(["[对照式舆防卫战的两条路线和同名说明](season-guides.md#defense-desk)", ""])
    if key == 10021123:
        lines.extend(["1.1 和 1.3 的前一步与酬劳页面都检查《资质考核·外围》。1.4 起保留这条链，"
                      "两步改查等级 1。另一个[调查目标](#history-10021201)检查的委托是《资质考核》。", ""])
    if key == 10020179:
        lines.extend(["1.1 至 2.4 的拉力委托提示检查本步状态 3。2.5 起改查[《芬芳之托》](#detour-225060101)"
                      "里看过卡片、和家人交谈的进度。", ""])
    if key == 4025201:
        lines.extend(["安比的通信录原本检查这一步的状态 1。2.5 同时接受[伊埃斯转告安比来访](#detour-225070101)"
                      "这一步的状态 1。该条件和实际发出邀约分开记录。", ""])
    return lines
