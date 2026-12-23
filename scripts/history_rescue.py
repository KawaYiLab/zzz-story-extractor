"""Read the rescue route separately from scenes with no located call."""

from zzz_story.playback.epilogue_reading import routed_lines
from zzz_story.playback.preview import letter_text, line_text


def _excerpts(view, scenes):
    if not scenes:
        return []
    groups = (
        (3019004, "向汀曼大师打听妹妹", "汀曼大师的署名由出场姓名、角色和说话时的站位推定。"),
        (3019034, "Fairy 询问谁能操作 HDD", "两种回答都会让 Fairy 接手辅助工作。"),
        (3019032, "向谁打听幸存者", "两个选项都接到 Fairy 的建议。选择出发后只切换镜头。"),
        (3019014, "锁定旧工地 · 救援助手2号", "这两段都出现了哲的同一句请求，脚本没有按主角区分版本。"),
        (3019035, "锁定旧工地 · 救援主人", ""),
        (3019018, "录像带纸盒里的字条", ""),
        (3019023, "地点提示", ""),
        (3019029, "找回车和影片", "只有铃的三句有署名。最后一个选项跳到空白段。"),
    )
    lines = ["**搜救线索与录像店见闻**", ""]
    for n, title, note in groups:
        scene = scenes[f"perform:{n}"]
        rows = routed_lines(view, scene)
        scene.setdefault("lines", {})[view.side] = rows
        lines.extend([f"<details><summary>{title} · {len(rows)} 行</summary>", ""])
        if note:
            lines.extend([note, ""])
        lines.extend([*view.dialogue(scene["media"], label=None), "</details>", ""])
    return lines


def _fragments(view, catalog):
    lunch, search = (catalog["contexts"][k]["readings"][view.side] for k in ("3019027", "3019028"))
    lines = [
        "### 还不能定位到任务的片段", "",
        "下面各段按内容分组。脚本能确定一段之内怎样接话，段与段之间的播放位置待核实。", "",
        "**午饭的约定**", "",
        *line_text(lunch, side=view.side),
        "这个选项后还有一句，现有文本没有保留原文。", "",
        f"<details><summary>搜索铃的计划 · {len(search)} 行</summary>", "",
        "两版都提到从道路监控中找车，再到空洞深潜系统查看结果。发言人姓名缺失，以下保留原文称呼。", "",
        *line_text(search, side=view.side),
        "</details>", "",
        *_excerpts(view, catalog["excerpts"]),
    ]
    if not catalog["scenes"]:
        return lines
    titles = {f"perform:{r['perform']}": f"《{r['title']}》" for r in catalog["registrations"].values()}
    titles["perform:1019004"] = "回到六分街"
    lines.extend([
        "《伴生灾害》和《寻人启事》都登记了标题，但没有列入回放。两个视角共用哲寻找铃的原文。", "",
    ])
    for token, title in titles.items():
        scene = catalog["scenes"][token]
        rows = routed_lines(view, scene)
        scene.setdefault("lines", {})[view.side] = rows
        if token == "perform:1019004":
            lines.extend([f"**{title}**", "", *view.dialogue(token, label=None),
                          "这句旁白也出现在转场提示里。两处文字相同，尚未找到触发这次转场的任务。"
                          "另一份转场脚本只留下了指令，缺少对应原文。", ""])
        else:
            lines.extend([f"<details><summary>{title} · {len(rows)} 行</summary>", "",
                          *view.dialogue(token, label=None), "</details>", ""])
    return lines


def _parallel(view, route, span):
    samples, story = route["samples"], route["independent_path"]
    old, new = route["family"]["variants"]
    lines = [
        '<a id="rescue-versions"></a>', "", "### 旧主线和代理人秘闻有什么区别", "",
        f"{span(samples['alternate'])} 的样本中，影像档案架收录了「法厄同」秘闻《只是录像店平凡的一天》。"
        "两版都寻找铃，也都要问过治安官和三组幸存者。以下按各自的任务连接对照。", "",
        "| 剧情节点 | 旧主线 | 代理人秘闻 |",
        "| --- | --- | --- |",
        "| 进货 | 商量进货时要看塔维斯的私信 | 连续两次商量进货，再去临街出口集合 |",
        "| 拉面店 | 目标指向店铺，有拉面店交互 | 同一人物换了站位，目标上没有挂店铺交互 |",
        "| 返回临街出口 | 查看私信，再回家使用 HDD | 直接接到回家搜索铃的行踪 |",
        "| 第二次搜救 | 回家出发后还有旧工地目标，再和家人交谈 | 回家出发后，下一个目标就是和家人交谈 |", "",
        f"**「家人」成就**　{span(old['versions'])} 检查与家人交谈的目标。"
        f"{span(new['versions'])} 检查旧主线的旧工地目标或秘闻的最后一次交谈，完成任一项即可。", "",
        f"**交谈内容为何变了**　{span(samples['old_description'])} 的 {len(samples['old_description'])} 份原文里，"
        "交谈说明提到铃已平安脱险。2.5 和当前版用同一目标询问绳网晋升后的打算。", "",
        f"<details><summary>展开秘闻的 {len(story['steps'])} 个连续目标</summary>", "",
    ]
    for i, row in enumerate(story["targets"], 1):
        lines.append(f"{i}. {view.title(row['step'])}")
    lines.extend([
        "", "前两步的目标文字相同，分别指向工作室里两组不同站位。另有一项「查看私信」没有前后连接，"
        "不能凭编号放在临街出口和回家之间。两次搜救共用旧版委托，但检查的任务状态不同，"
        "暂未确认秘闻沿用了哪些关卡对白。", "",
        "2.5 的秘闻入口同时检查另一项驱动盘引导和「在空洞的中心呼唤…？」末尾的休息目标。"
        "同一行另有旧工地完成检查，具体用途待核实。2.6 起的入口表缺少这两列。", "",
        "</details>", "",
    ])
    if letter := route.get("return_letter"):
        lines.extend([
            '<a id="rescue-letter"></a>', "", "### 塔维斯什么时候得知铃平安了", "",
            "塔维斯在私信里问起铃的平安，还答应下次免费提供影片。两种回复都接到同一句致谢。"
            "旧私信检查了一个没有名称、没有前后连接的任务。无法确定它和家人交谈的先后。", "",
            "进货、搜救和报平安三段私信在另一组联系人下也有相同原文和选项。"
            "旧主线只明确要求读过前两段，重复登记不代表收到了多封相同的消息。", "",
            "<details><summary>展开报平安的私信</summary>", "",
            *letter_text(letter["routes"][view.side]), "</details>", "",
        ])
    return lines


def rescue_notes(view, source, tasks, span):
    route = source["rescue_route"]
    old, new = route["replays"]
    first, second = (tasks[m["step"]]["playback"]["battles"][0]["calls"] for m in route["missions"])
    lines = [
        '<a id="rescue-order"></a>', "", "## 两次搜救之间发生了什么", "",
        "从[商量进货](#history-10020277)到[旧工地搜救](#history-10020266)有 19 个目标。"
        "前后两次检查私信，第一次在商量进货时，第二次在[返回临街出口](#history-10020259)之后。"
        "第二封私信要求临街出口目标已完成，暂时看不出要先和埃珐说话还是先看私信。", "",
        f"1. [地铁空洞搜救](#history-10020261)有 {len(first)} 段关卡对白，"
        f"其中 {sum(c['interaction'] for c in first)} 段有交互要求。其余两段的启动方式待核实。",
        "2. 第一次搜救后，任务依次指向[治安官](#history-10020258)、[时尚女性](#history-10020262)、"
        "[两名青年](#history-10020265)和[电玩店少女](#history-10020263)。",
        f"3. [回家开始第二次搜救](#history-10020264)有 {len(second)} 段关卡对白，需要交互。"
        "之后的任务目标才写明旧工地。", "",
        f"**回放何时解锁**　{span(old['versions'])} 的样本检查旧工地目标是否完成。"
        f"{span(new['versions'])} 保留旧目录，解锁改查另一条搜救路线的末步。"
        "两份目录都只列出《满足客户期待》和《回家》。", "",
        "**与家人交谈**　[这个目标](#history-10020280)接在旧工地之后。"
        "从 2.5 起，原先通往搜救的驱动盘引导不再连接进货准备，"
        "[另一项驱动盘引导](#history-10021185)可以直接接到与家人交谈。", "",
    ]
    if "samples" in route:
        lines.extend(_parallel(view, route, span))
    if catalog := source.get("rescue_catalog"):
        lines.extend(_fragments(view, catalog))
    return lines
