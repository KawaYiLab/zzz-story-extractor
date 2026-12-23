"""Reader-facing links from the intermission to the third chapter and back."""

from __future__ import annotations


def _catalog(replay, book):
    return " → ".join(
        f"[《{item['title']}》]({book}#entry-{replay['episode']}-{item['position']})" for item in replay["entries"]
    )


def chapter3_notes(view, source, span):
    opening, audio = source["assessment"]["chapter3_replays"]
    info = source["chapter3"]
    gate, tower, visit = info["opening"], info["investigation"], info["welcome"]
    prompt = info["independent_audio"]
    book = f"Chapter03-{view.side}.md"
    route = f"Chapter03-route-{view.side}.md"
    sibling = "哲" if view.side == "F" else "铃"
    rows = [
        '<a id="chapter3-replays"></a>', "", "## 第三章回放与主城任务", "",
        "### 从安比的邀约到芭莱大厦", "",
        f"[回家交谈](#history-4025209)后，任务表先列出[等级目标](#history-4025210)，再接到"
        f"[和{sibling}看电视](#history-10020304)。2.5 起还有一条[同名来信入口](#history-4025212)"
        "直接接到看电视。没有证据要求把两条来信路线依次走完。", "",
        f"**{opening['name']}**　{_catalog(opening, book)}", "",
        f"{sibling}提到电视录像已经准备好。远景案的前瞻节目播出后，妮可说起芮恩发来的空白信息，"
        "安比约大家在芭莱大厦附近会合。看电视仍属于第二章间章。"
        f"[下一项调查委托]({book}#step-10020305)检查整个幕间任务是否完成。看电视的任务表没有列出后继。", "",
        "| 任务表样本 | 看电视的前置任务 | 条件中的绳网等级 |",
        "| --- | --- | --- |",
    ]
    for row in gate["variants"]:
        tasks = "、".join(f"[`{s['step']}`](#history-{s['step']})" for s in row["sources"])
        levels = ("均为 " if len(row["sources"]) > 1 else "") + str(row["sources"][0]["level"])
        rows.append(f"| {span(row['versions'])} | {tasks} | {levels} |")
    rows.extend([
        "", "2.5 的目标文字仍写着升到 30 级，两个前置任务的完成条件都已改为等级 1。"
        "报刊亭里关于芭莱大厦的报道，此前检查等级目标是否开始，2.5 改为检查看电视是否完成。", "",
        "### 《诡异的来信》有两种战斗入口", "",
        f"**{tower['replay']['name']}**　{_catalog(tower['replay'], book)}", "",
        f"- **直接进入关卡**　[《初入大厦》之后的三段对白]({route}#route-10020305)依次涉及电梯、"
        "一闪而过的身影和身份认证卡。第一段需要交互，第三段也要先与场景对象交互。"
        "进入下一区域后，脚本才调用《不明视线》。",
        "- **棋盘战斗**　其中一场把《不明视线》列在战前。两种入口都把《约会事故》《新合作者》依次列在战后。"
        "两种入口分开核对，正文只读一次。", "",
        "### 回到录像店后，录音何时播放？", "",
        f"**{audio['name']}**　{_catalog(audio, book)}", "",
        "兄妹和芮恩告别时说要赶回店里。"
        f"[工作室的三句问候]({book}#city-perform-30300033)里，珂蕾妲和格莉丝先打招呼，"
        f"{sibling}请她们进门，说已经拿到了破解后的存储单元。"
        f"[顺读稿]({route}#route-10020324)将这段交谈放在《再会芮恩》和《数据读取》之间。"
        "这个位置有任务目标和两位主角的对白支持，主城调用时机仍待核实。", "",
        "《数据读取》结尾，Fairy 检测到旧都陷落前夕的音频。《牲鬼》开头接着载入录音。"
        f"[另一条音频提示](#history-{prompt['task']})复用了“返回录像店”和播放录音的文字。"
        f"它在[重建账号](#history-{prompt['window']['after']})完成后满足开启条件，"
        f"在[执照交谈](#history-{prompt['window']['active']})开始时满足结束条件。"
        "没有找到再次播放录音的调用。", "",
        "<details><summary>核对回放目录、主城对象和关卡调用</summary>", "",
        f"三节回放的条目与解锁条件在 {len(opening['versions'])} 份任务和回放样本中一致。"
        "回放解锁只说明进度，主城交互怎样写入任务状态仍待确认。", "",
    ])
    for item in (opening, tower["replay"], audio):
        window = " → ".join(map(str, item["route_steps"]))
        rows.append(f"- 《{item['name']}》　任务范围 `{window}`，解锁条件 `{item['condition']}` "
                    f"检查 [`{item['replay_gate']}`]({book}#step-{item['replay_gate']}) 已完成。")
        for entry in item["entries"]:
            if comic := entry.get("comic"):
                rows.append(f"  - 《{entry['title']}》的时间轴 `{comic['timeline']}` "
                            f"有 {comic['marker_count']} 个按时间递增的气泡标记。")
    rows.extend([
        f"- 调查目标的开启条件 `{gate['parent_condition']}` 检查父任务 `{gate['parent']}`，"
        f"完成条件 `{gate['completion']}` 检查委托 `{gate['mission']}`。",
        f"- 街角的芮恩和回店的珂蕾妲都有“交谈”交互。回店时的任务对象是珂蕾妲 `{visit['target']}`，"
        f"哲视角脚本里另有格莉丝 `{visit['supporting_object']}`。"
        f"`{visit['media']}` 和 `{visit['aliases'][0]}` 共用脚本和原文。",
        "", "关卡内的调用按完成回调和检查点顺序排列。无索引台词的时间轴也保留位置。", "",
        "| 阶段 | 演出 | 节点 | 前一项的顺序依据 |",
        "| --- | --- | --- | --- |",
    ])
    phases = {"before": "战前", "during": "关卡内", "after": "战后"}
    reasons = {"configured_list": "列表位置", "battle_phase": "战斗阶段", "checkpoints": "检查点", "finish": "完成回调"}
    for call in tower["calls"]:
        proof = call["predecessors"][0]["proof"] if call["predecessors"] else None
        how = reasons[proof["kind"]] if proof else "首项"
        label = f"`{call['media']}`"
        if not call["has_text"]:
            label += "（无索引台词）"
        node = f"`{call['area']}` 的 `{call['node']}`" if call["node"] is not None else "—"
        rows.append(f"| {phases[call['phase']]} | {label} | {node} | {how} |")
    rows.append("")
    for w in tower["writes"]:
        interaction = "、".join(map(str, w["required_interactions"]))
        rows.append(f"- 区域 `{w['previous_area']}` 的交互节点 `{interaction}` 位于切换路径上。"
                    f"节点 `{w['write']}` 将 `{tower['variable']['name']}` 写成 {w['value']}，"
                    f"节点 `{w['activate']}` 激活检查点，进入 `{w['area']}`。")
    rows.extend([
        "", "战斗组从 1.4 样本起出现。2.0 起战前列表多了一个没有索引台词的条目。"
        f"棋盘候选和战斗类型可同时核对的样本为 {span(tower['board']['typed_versions'])}。"
        "这些历史表无法证明当时的关卡脚本和当前完全相同。", "",
        "</details>", "",
    ])
    return rows
