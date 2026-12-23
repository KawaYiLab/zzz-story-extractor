"""Reader-facing summaries of the verified message and time predicates."""

from __future__ import annotations

from zzz_story.playback.legacy_letters import thread_note
from zzz_story.playback.preview import letter_text
from zzz_story.playback.visit_chats import MEETING_LOG, chat_text


def isolated_notes(view, source, span):
    letters = source.get("isolated_letters", ())
    if not letters:
        return []
    rows = ['<a id="isolated-letters"></a>', "", "## 两封需要单独核对的私信", ""]
    for item in letters:
        group = item["group"]
        if group == 99007:
            rows.extend([
                "### 牧羊人发来的零号空洞合作邀请", "",
                thread_note(group), "",
                "私信目标 `10020174` 和使用空洞深潜系统的 `10020175` 都没有父任务、前置或后继。"
                "前者检查私信状态，后者检查《资质考核·外围》。旧表中两处提到的 `1228010102` 同时出现在"
                "外围和前线的配置中，不能用来连接这两个目标。"
                "1.1 至 1.3 的[哨站作战电脑](#history-10021112)也检查过外围，之后该目标改查等级。", "",
            ])
        else:
            rows.extend([
                "### 月城柳来信谈录像带", "",
                "《火狱骑行》完成后，插曲有七个连续目标。最后一步的交互对象是卧室里的床。", "",
                " → ".join(view.title(k) for k in item["objectives"]), "",
                thread_note(group), "",
                "《火狱骑行》清单中有两条“查看凯撒发来的信息”，但任务指针从 `4040141` 直接连到 `4040130`。"
                "`4040142` 检查的恰好是月城柳的私信组，`4040143` 没有该条件。"
                "两项都没有前后连接，不能把这封信当作凯撒的来信插入第四章。", "",
                "《意外的新顾客》达到状态 3 后，满足 `1301010020` 的开启条件。消息入口检查它的状态 3。"
                "中间步骤的完成条件 `1040890103` 尚未查明具体操作。", "",
            ])
        rows.extend([
            f"<details><summary>阅读私信 · {item['name']}</summary>", "",
            *letter_text(item["route"]), "</details>", "",
            f"消息组 `{group}` 的脚本核对范围为 {span(item['scripts'])}，"
            f"其中 {len(item['text'])} 份有中文原文。入口字段可核对到 {item['access_fields'][-1]}，"
            "后续样本缺少该字段。", "",
        ])
    return rows


def _letters(view, group, scripts):
    if group not in scripts:
        return []
    item = scripts[group]
    title = {
        10201: "牧羊人的急事与车库暗号", 90201: "首次晋升通知", 90203: "第二次晋升前的面谈邀请",
        3020075: "专业挑战室的新内容",
    }[group]
    body = letter_text(item["routes"][view.side])
    lines = [
        f"<details><summary>阅读私信 · {title}</summary>", "",
        *(line.replace("{NICKNAME}", "（绳网昵称）") for line in body),
    ]
    if group == 90201:
        lines.extend([
            "最后还有一张表情。1.1 至 2.4 的样本在表情之后另有一行无正文的控制记录。"
            "1.1 至 1.7 的两个回复分支都曾提到空洞观测数据，此处采用当前文本。", "",
        ])
    elif group == 90203:
        lines.extend(["最后两项回复均未配置下一段。私信不能证明面谈已经开始。", ""])
    elif group == 3020075:
        lines.extend(["会话名称和发信人名称不同，署名按每条私信的两个发送人字段核对。", ""])
    return [*lines, "</details>", ""]


def contact_details(checks, scripts):
    for row in checks.get("message_conditions", ()):
        names = "、".join(name for _, _, name in scripts.get(row["group"], {}).get("speakers", ()) if name)
        values = row["versions"]
        extra = "，还有其他条件" if len(row["gates"]) > 1 else ""
        yield (f"- {values[0]} 至 {values[-1]} 的私信组 `{row['group']}`（{names or '联系人待核'}）"
               f"读取状态 {row['state']}{extra}。完整条件 `{row['expression']}`。")
    if trial := checks.get("other_trial"):
        for period in trial["history"]:
            values = period["versions"]
            yield f"- 独立晋升任务 {values[0]} 至 {values[-1]} 的开启条件 `{period['activation']}`。"
        yield "- `1399002110` 检查消息组 90203 的状态 2，`1399002115 / 1399002120` 分别读取委托 19900102 状态 0 和 2。"
    if visit := checks.get("visit"):
        yield "- 1.4 起，伙伴事件的委托和首步均标记安比。更早的三个样本中，这两个角色字段都是 0。"
        for part in visit["steps"]:
            yield f"- 会面步骤 `{part['step']}`，对象 `{part['tag']}`，站位 `{part['position']}`，初始姿态 `{part['pose']}`。"
        if chats := visit.get("chats"):
            yield "- 只有首个目标启用 `Hamburger:true`。三个目标的动作参数不同，都没有列出默认交互。"
            yield "- 会面末步与 `4025208` 的目标同名，说明只差句末标点。后者没有配置任务对象。"
            for scene in chats["scenes"]:
                media = "、".join(f"`{k}`" for k in scene["media"])
                yield f"- 演出 {media} 注视对象 `{scene['object']}`。角色进场和对白都在同一槽位。"
            yield "- 会面开场请求退出转场 `50020`，加载页 `60020`，没有指定落点。"
            other = next(t for t in chats["tips"] if not t["script_request"])
            yield (f"- 另一条文字「{other['text']}」与加载页 `{other['tip']}` 相同。"
                   f"转场 `{other['transition']}` 的指定落点关闭，这几份脚本未调用它。")
    for group in checks.get("message_comparisons", ()):
        if group in scripts:
            script = scripts[group]
            samples = "、".join(script["same_script"])
            yield f"- 私信组 `{group}` 的发送人、段落跳转和文字键顺序一致的样本　{samples}。"


def contact_notes(view, row, scripts, track):
    key = row["step"]
    checks = row.get("playback", {})
    lines = []
    for path in checks.get("time_paths", ()):
        if not path["offset"]:
            message = "早期完成条件检查游戏时段“凌晨”，2.5 起不再检查这个时段。"
        else:
            message = f"早期这段任务从[凌晨目标](#history-{path['start']})开始，不能单靠“夜深了”区分。"
        lines.extend([f"{message} [对照八个同名目标](#night-order)", ""])
    if checks.get("other_trial"):
        lines.extend([
            "**独立的《绳之道Ⅱ》**　1.4 起出现另一条任务线。先查看牧羊人的私信，再去老地方见他，"
            "最后到 H.D.D 查看紧急委托。它与这里的面谈共用同一个对象，两个后续目标也同名。", "",
            "1.4 至 2.4 的独立路线还检查[《小小大失控》完成](#history-10020203)。"
            "2.5 起去掉了这项检查。独立路线里，面谈和下一步检查的委托状态分别为 0、2。"
            "只有早期幕间的[试炼目标](#history-10020303)直接检查状态 3。", "",
            "下面的私信属于独立任务。面谈对白适合对照两条路线，具体由哪条发起仍待确认。", "",
        ])
    if checks.get("visit"):
        lines.extend([
            "**玩具店附近**　安比的会面委托依次要求打招呼、聊正事、打断沉思。三个目标都指向安比，"
            "对应三个不同站位。末步完成可解锁回忆《永远年轻，永远相信》。"
            f"[公开录像]({MEETING_LOG})里，回忆的对白在第三个目标播放，结束后安比才说出那句赤字的感想。", "",
            f"这一步检查的是整个会面委托完成。随后分别连到{track(view, [4025208])}和{track(view, [4025209])}。"
            "前者与委托末步同名，两项后继没有相互连接。", "",
        ])
        if chats := checks["visit"].get("chats"):
            earlier, current = chats["openings"]
            lines.extend([
                f"1.1 至 2.4 的六份样本里，安比的第一句是「{earlier['text'].rstrip('。')}」。"
                f"2.5 和当前原文改为「{current['text'].rstrip('。')}」。其余文字相同，选项跳转按当前脚本核对。", "",
                "<details><summary>阅读安比在玩具店旁的对话</summary>", "",
                *chat_text(chats, view.title), "</details>", "",
            ])
    notes = {
        10020146: "牧羊人私信的条件读取上篇首步状态 1。私信里提议在录像店的后门停车场见面，"
                  "任务写的是去车库。暗号是“火焰——雷霆”。",
        10020151: "有一组私信读取这一步完成，还同时检查另一项委托和数值 999 的等级条件。仅完成回家目标不能证明一定收到新消息。",
        10020234: "早期有两组私信读取这一步完成，还各自检查等级数值 29 或 999。它们没有给出固定收信顺序。",
        10020243: "1.1 至 2.4 的牧羊人私信同时列出这一步和第一次晋升试炼。2.5 起两项引用都消失，"
                  "不能直接改挂到[另一个查看牧羊人信息的目标](#history-10021183)。",
        10020259: "早期搜救群聊检查这一步完成。随后[查看私信](#history-10020255)要求同一消息组状态 2。"
                  "Fairy 在最后一条消息里说明会在 HDD 同步搜索结论，接下来才是[回到设备前](#history-10020260)。",
        10020270: "格莉丝的私信读取的是本步状态 1，不能把它放在休息之后当作必读消息。两项末尾回复都指向未收录的下一段。",
        10020278: "塔维斯问是否接受新方案，两个不同的回复按钮发送同一句答复，都会继续到索要片源清单。"
                  "[另一个确认提议的目标](#history-10020279)没有前后连接。",
        10020279: "确认提议的选项已经出现在[塔维斯的进货消息](#history-10020278)里。这个目标没有前后连接，确切位置待核实。",
        10021135: "克萝拉的一组私信检查这一步和另一项任务同时完成。不能仅凭返回录像店就认定收到联络。",
        10021144: "另一组克萝拉的私信检查这一步和另一项任务同时完成，两组来信不能按消息编号接读。",
        10021163: "早期前置是[查看宣传员的私信](#history-10021162)，检查消息组状态 2。"
                  "2.5 改接[另一个同名目标](#history-10021186)，后者没有沿用消息组条件。",
        10021186: "和[早期步骤](#history-10021162)的说明相同。只有后者曾直接检查活动宣传员的消息。",
        4025205: "1.1 至 2.4 的任务表在[夜深休息](#history-4025204)之后接到这里。2.5 起这条连接被移除。"
                 "夜里的私信问数学，和次日主动约安比见面用的消息组不同。",
        4025206: "选择先问安比忙不忙，会多一轮问答。直接问今天有没有空则跳过这轮。"
                 "两条路线最后都到玩具店话题，末尾两项回复汇合到没有正文的记录。任务检查会面首步状态 1。",
        4025208: "会面委托的末步也叫“打断安比的沉思”。本步没有父任务和后继，无法证明玩家需要重复交谈。",
        4025210: "1.1 至 1.3 样本要求 34 级，1.4 至 2.4 要求 30 级。2.5 起文字仍是 30 级，条件数值已改成 1。",
        4025212: "这条分支直接接到[一起看电视](#history-10020304)，没有继承发出邀约和会面委托的条件。",
    }
    if key in notes:
        lines.extend([notes[key], ""])
    for group in checks.get("message_comparisons", ()):
        lines.extend(_letters(view, group, scripts))
    return lines
