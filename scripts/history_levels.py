"""Player-facing summary of the historical battle configurations."""

from __future__ import annotations


def level_notes(view, source, track, span):
    a = source["assessment"]
    replays = a["replays"]
    first, second = (r["title"] for r in replays[-3:-1])
    rows = [
        '<a id="assessment"></a>', "", "## 第一次进入零号空洞", "",
        "1.1 至 1.3 的《资质考核·外围》列出两场候选战斗。其中一场的"
        f"战前列表依次是影片《{first}》和交谈《{second}》。交谈最后，雅让对空六课准备迎敌。"
        "同一节回放还收录了柳归还领航邦布的《后会有期》，这段没有登记在该场战斗的战后列表里。", "",
        f"[读三节回放原文](season-branches-{view.side}.md#objective-10021202) · "
        "[核对作战电脑](#history-10021112) · [查看酬劳](#history-10021123) · [接回伊埃斯](#history-10021113)", "",
        "| 样本 | 玩家需要推进到哪一步 | 回放解锁 |",
        "| --- | --- | --- |",
        "| 1.1 至 1.3 | [兄妹下楼商议](#history-10021109) | 《禁区调查》 |",
        "| 1.1 至 1.3 | [和六课成员聊聊](#history-10021113) | 《神秘遭遇》《领航追击》 |",
        "| 1.4 至 2.4 | [新版考核后与六课交谈](#history-10021202) | 三节一起解锁 |",
        "| 2.5 起 | 新版考核或[独立委托](#detour-225040101)中与六课交谈 | 满足任一路线即可 |", "",
        "**为什么会有两个考核目标？**　1.4 的任务表保留了旧的五步，把完成条件都改成等级 1。"
        "随后增加《资质考核》、哨站教学和接人。旧战斗的战前列表也清空了，无法据此认定玩家要考两次。", "",
        track(view, [10021200, 10021201, 10021202, 10021203, 10021204]), "",
        "第一项完成后满足考核的入口条件，第二项检查委托状态 3。问完考核结果后，目标是开启「战线肃清」。"
        "这里检查作战电脑的引导组，未要求打完「战线肃清」。", "",
        track(view, [10021205, 10021206, 10021207, 10021208, 10021209]), "",
        "2.5 新增的《「零」异事件》也有上面十步。两条路线到告别为止，目标、说明、对象和完成条件逐项相同。"
        "独立委托到这里结束，原任务后面还有[家人来接](#history-10021210)。", "",
        "<details><summary>核对战斗事件、回放顺序和两套任务编号</summary>", "",
        "- 外围考核有两层地图。战斗候选表列出 `30111251`、`30111255`，没有给出必经顺序。"
        "后者有 `Battle` 事件 `199003009`，另有 `Event` 类型的同号引用。两个入口不能混用。",
        "- 早期作战电脑目标与查看酬劳的引导共用条件 `1071040040`，参数指向 `122810101`。"
        "1.1 和 1.3 可核实任务、战前列表及原文，1.2 另核实了战斗和回放登记。",
        "- 新考核和「战线肃清」的两个战斗事件都指向 `19900171`，未在对应关卡表中找到资源。"
        "无法沿用外围考核的战前列表。",
    ]
    for step in a["pairs"]:
        rows.append(f"- [原目标 `{step['step']}`](#history-{step['step']}) 与独立委托 `{step['alternative']}`")
    rows.extend(["", "按录像带目录核对八个位置", ""])
    for r in replays:
        rows.append(f"- `{r['episode']}` 第 {r['position'] + 1} 段《{r['title']}》　`{r['media']}`")
    rows.extend([
        "", "</details>", "", '<a id="battle-entries"></a>', "", "## 同一委托的不同战斗入口", "",
        "两次搜救和《小小大失控》早期已有棋盘地图。1.4 样本出现和当前关卡一致的战斗组，"
        "同时保留地图。无法从这两套配置推断每位玩家走的是哪条路线。", "",
        "| 主城目标 | 关联委托 | 关卡入口与资源一致的样本 |",
        "| --- | --- | --- |",
    ])
    for item in source["level_registrations"]:
        name = view.quests[item["mission"]]["name"]
        rows.append(f"| {track(view, [item['step']])} | 《{name}》 | {span(item['versions'])} |")
    rows.extend([
        "", "《绳之道Ⅰ》《绳之道Ⅱ》各有另一个同名入口，检查原委托的状态 2，"
        "两套入口共用战斗组。不能把主城完成条件里的状态 3 套到这里。", "",
        "《以真乱假》有两个入口通往同一处地铁关卡。只有一个入口列出战后对白，"
        "可在[《洞中谍》上篇第六段](#history-10020146)对读。", "",
        "<details><summary>核对同名委托、棋盘事件和关卡登记</summary>", "",
        "同名委托的开启条件都读取原委托状态 2，有些还要满足其他条件。"
        "下表按完整表达式保留各项检查。映射表只提供查找关系。", "",
    ])
    for alt in source["mission_variants"]:
        if alt["kind"] == "mapping":
            kind = f"{span(alt['mapping_versions'])} 样本有映射，无独立战斗组"
        else:
            label = "共用" if alt["kind"] == "shared_group" else "另设"
            kind = f"{label}战斗组 `{alt['group']}`，事件 `{alt['event']}`，关卡 `{alt['level']}`"
        rows.append(f"- 《{view.quests[alt['original']]['name']}》同名委托 `{alt['mission']}`，"
                    f"开启条件 `{alt['activation']}`。{kind}。")
    rows.extend(["", "下列棋盘候选来自 1.7 起的表。只有到 2.5 的样本能核对事件类型。"
                 "后续样本只剩编号，不能把普通事件也计为战斗。候选列表不表示过关顺序。", ""])
    for entry in source["board_checks"]:
        title = view.quests[entry["mission"]]["name"]
        matched = "、".join(f"`{r['event']}`" for r in entry["typed_links"]) or "无"
        rows.append(f"- 《{title}》列出 {len(entry['candidates'])} 个候选，已核对的战斗事件　{matched}")
    return [*rows, "", "</details>", ""]


def level_summary(key, checks):
    if checks.get("post_battle"):
        return [
            "**第六段在战后**　11 号先说战斗已经解决，最后提议离开空洞。"
            "这段列在地铁战斗的战后演出里。同名委托的另一场战斗也用这个关卡，战后列表却是空的。"
            "这里能定位到一场战斗的结尾，不能断定每条路线都会播放。", "",
        ]
    if key in (10020203, 10020261, 10020264):
        return [
            "**入口有变化**　1.1 至 1.3 的样本已登记委托和棋盘地图。"
            "1.4 起才对上当前战斗组、关卡资源和区域配置。"
            "[核对同名委托和战斗入口](#battle-entries)", "",
        ]
    if key in (10021160, 10021210):
        return [
            "**家人来接**　[早期目标](#history-10021160)和[后来新增的目标](#history-10021210)"
            "共用兄妹站位。家人提到伊埃斯变重、以太溶液和去「涡轮」找恩佐，"
            "与[改装店目标](#history-10020045)吻合。只收录一次交谈，尚无两次播放的证据。", "",
        ]
    if key in (10021112, 10021123):
        return ["[对照考核战前的影片、交谈与查看酬劳的引导](#assessment)", ""]
    if checks.get("assessment_peer"):
        return ["[核对两条考核路线的共同目标](#assessment) · [查看独立委托](#detour-225040101)", ""]
    return []
