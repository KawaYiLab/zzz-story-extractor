"""Read version-aware task order separately from verified script order."""

from __future__ import annotations

import json
from collections import defaultdict
from html import escape

from scripts.history_chapter3 import chapter3_notes
from scripts.history_city import city_details, city_notes, city_summary
from scripts.history_contacts import contact_details, contact_notes, isolated_notes
from scripts.history_detours import detour_notes, reader_details
from scripts.history_guides import guide_links, guide_page
from scripts.history_levels import level_notes, level_summary
from scripts.history_rescue import rescue_notes
from zzz_story.clean import clean_text
from zzz_story.playback.epilogue_reading import routed_lines


def _versions(versions):
    return "、".join(versions)


def _span(versions):
    return versions[0] if len(versions) == 1 else f"{versions[0]} 至 {versions[-1]}"


def _title(view, key):
    return view.title(key).replace("[", "［").replace("]", "］")


def _track(view, steps):
    return " → ".join(f"[{_title(view, k)}](#history-{k})" for k in steps)


def _branch(view, key):
    return f"season-branches-{view.side}.md#objective-{key}"


def _configuration(variant, view):
    facts = variant["configuration"]
    previous = "、".join(map(str, facts["previous"])) or "无"
    following = "、".join(map(str, facts["next"])) or "无"
    parts = [f"前置 {previous}", f"后续 {following}"]
    if facts["activation"]:
        parts.append(f"开启条件 `{facts['activation']}`")
    if facts["completion"]:
        parts.append(f"完成条件 `{facts['completion']}`")
    for check in facts.get("checks", ()):
        if check["source"] == "MessageGroupConfig":
            parts.append(f"私信组 {check['group']}，状态 {check['status']}")
        else:
            parts.append(f"引导组 {check['group']}")
        if path := check.get("path"):
            relation = "入口检查起点状态 3" if check["relation"] == "reads_state_3" else "入口和起点共用完成条件"
            parts.append(f"{relation} `{check['gate']}`，路径为{_track(view, path)}")
    if override := facts.get("target_override"):
        parts.append(f"旧目标「{escape(clean_text(override, view.side).text)}」")
    return f"- **{_versions(variant['versions'])}**　" + " · ".join(parts)


def _transition_notes(settings, view, key):
    if not settings:
        if key == 10021139:
            return ["旧版转场提示写到苍角打断罗兰的话，向他报到。本包缺少当前转场配置，无法核对现场调用。", ""]
        return []
    lines = []
    if key == 10020250:
        row = settings[10228]
        before, after = row["current_positions"]
        lines.extend([
            f"当前版本的次日落点距这次商议的站位约 {before['distance']:.2f} 米，"
            f"距[下一次同名目标](#history-10020253)的站位约 {after['distance']:.2f} 米。"
            "这支持先约定进货、次日再约见面地点的读法。距离本身不能确定发起人。", "",
        ])
    if key == 10020247:
        variants = settings[10142]["variants"]
        enabled = [v for g in variants if g["configuration"]["enabled"] for v in g["versions"]]
        disabled = [v for g in variants if not g["configuration"]["enabled"] for v in g["versions"]]
        if enabled and disabled:
            lines.extend([
                f"{_versions(enabled)} 样本启用了指向[翌日门口任务](#history-10020179)的落点。"
                f"{_versions(disabled)} 和当前配置关闭了指定落点，仍保留休息提示。", "",
            ])
    if key in (10021175, 10021139):
        row = settings[10165 if key == 10021175 else 10232]["current"]
        if row["enabled"] and (loading := row.get("loading")):
            text = clean_text(loading["text"], view.side).text.replace("\n", " ")
            lines.extend([
                f"这个目标对应的落点有一条转场提示「{escape(text)}」。"
                "尚未找到请求这次转场的脚本，提示仅供对照。", "",
            ])
    if key == 10020152 and not settings[10162]["current"]["enabled"]:
        lines.extend(["选择休息才出现录像带提示。这里没有启用指定落点，不能据此判断角色已经下楼。", ""])
    return lines


def _actions(record, side):
    effect = record.get("effects", {}).get(side)
    if not effect:
        return []
    if effect["kind"] == "item":
        return [f"脚本在此显示物品 **{effect['title']}**。", ""]
    if effect["kind"] == "choice":
        return [f"**{effect['when']}** 记录当天出发的选择，脚本没有请求过夜转场。", ""]
    if effect.get("when"):
        return [f"**{effect['when']}** 才请求转场。{effect['otherwise']}会留在另一条分支。", ""]
    return ["这段脚本的转场无需额外选择。", ""]


def _differences(record):
    if versions := record["different_registration"]:
        yield f"{_versions(versions)} 的登记路径不同，未套用当前脚本。"
    if versions := record["only_line_breaks"]:
        yield f"{_versions(versions)} 与当前原文只差空行。"
    if versions := [v for v in record["different_text"] if v not in record["only_line_breaks"]]:
        yield f"{_versions(versions)} 的文字有差异，原文采用当前版本。"


def _scene(view, link, record):
    scene = record["scene"]
    scene.setdefault("lines", {})[view.side] = routed_lines(view, scene)
    kind = "另一条任务的相似场景" if "peer" in link else "对白对照"
    if link["category"] == "rescue_replay":
        kind = "回放影片"
    if link["category"] == "agent_replay":
        kind = f"回放 {link['position'] + 1}"
    note = link.get("note") or f"《{link['title']}》"
    lines = [
        f"**{kind}**　{note}", "",
        f"<details><summary>展开 {len(scene['routes'][view.side])} 行原文</summary>", "",
        *_actions(record, view.side),
        *(line.replace("{NICKNAME}", "（绳网昵称）") for line in view.dialogue(scene["media"], label=None)),
    ]
    matches = link["matching_samples"]
    if matches:
        lines.extend([f"与当前两个视角的登记和原文均相符的样本　{_versions(matches)}。", ""])
    for difference in _differences(record):
        lines.extend([difference, ""])
    lines.extend(["</details>", ""])
    return lines


def _details(view, row, resources, scripts):
    checks = row.get("playback", {})
    lines = [
        "<details><summary>版本、条件与节点依据</summary>", "",
        f"步骤 `{row['step']}`，父任务 `{row['parent'] or '无'}`。", "",
        *(_configuration(v, view) for v in row["variants"]),
        *contact_details(checks, scripts),
        *reader_details(checks, _span),
        *city_details(checks, _span),
    ]
    if city := checks.get("city_configuration"):
        lines.append(f"- {_span(city['versions'])} 的 {len(city['versions'])} 份主城表中，任务类型、区域、所属任务、"
                     "委托与目标列表一致。")
        if city["targets"]:
            lines.append(f"- 目标对象的身份、站位和初始姿态也一致。默认交互可核至 {city['defaults'][-1]}。")
        if extra := city.get("unresolved_field_39"):
            lines.append(f"- 主城任务另有一组编号 `{extra}`，用途未明，未用来推断演出。")
    if checks.get("patrol_comparison"):
        lines.append("- 罗兰相关的两段主城对白按今天与次日分别核对了节点顺序。另一份同编号站位的对白由柏莎发言，保留为冲突样本，不能并入罗兰路线。")
    if checks.get("store_comparison"):
        lines.append("- 改装店两段对话共用 16 组台词或选项。两份脚本各自保留出场、结尾和转场节点，未据此把两个进店任务串成必经顺序。")
    if versions := checks.get("matching_goals"):
        lines.append(f"- 目标与说明文字相同的样本　{_versions(versions)}")
    if fields := checks.get("objective_fields"):
        lines.append(f"- 目标类型 `{fields['kind']}`，区域字段 `{fields['section']}`、`{fields['sections']}`"
                     f"　{_versions(fields['versions'])}")
    for obj in checks.get("object_checks", ()):
        pose = obj["initial_pose"].get("id")
        names = "、".join(f"{x['name']} `{x['id']}`" for x in obj["interactions"]) or "未列交互"
        lines.append(f"- 对象 `{obj['tag']}`，站位 `{obj['position']}`，初始姿态 `{pose}`，"
                     f"{names}　{_versions(obj['versions'])}")
    if shop := checks.get("noodle_shop"):
        lines.extend([
            f"- 拉面店传送入口 `{shop['portal']}` 检查序章任务 `{shop['opening_step']}` 的状态 3，"
            f"杂货店入口 `{shop['grocery_portal']}` 则检查 `{shop['grocery_opening_step']}` 的状态 3。",
            f"- 本步引用 `{shop['completion']}`。杂货店成就 `{shop['achievement']}` 另用 "
            f"`{shop['achievement_condition']}`。两者的参数都是 `{shop['parameter']}`，无法据此定位写入动作。",
            f"- 午间问候事件 `{shop['noon_event']}` 引用语音 `{shop['noon_voice']}`。"
            "没有把它当成询问铃去向的对白。",
        ])
        for sample in shop["actions"]:
            pose = f"姿态 `{sample['meal_pose']}`" if sample["meal_pose"] else "未填写姿态"
            lines.append(f"- {_span(sample['versions'])} 样本有 {sample['actions']} 种动作配置，"
                         f"{sample['voices']} 种带语音。用餐事件{pose}。")
    for read in checks.get("journey_checks", ()):
        field = "开启" if read["field"] == "activation" else "完成"
        lines.append(f"- {_span(read['versions'])} 的旅程节点 `{read['node']}` 在{field}条件中读取状态 "
                     f"{read['state']}，完整条件 `{read['expression']}`。")
    for jump in checks.get("jump_without_node", ()):
        lines.append(f"- {_span(jump['versions'])} 的旅程跳转 `{jump['node']}` 没有同号节点。")
    teleports = defaultdict(list)
    for read in checks.get("teleports", ()):
        teleports[tuple(read["versions"]), read["state"], read["expression"]].append(str(read["reader"]))
    for (versions, state, expression), readers in teleports.items():
        lines.append(f"- {_span(versions)} 的传送入口 `{'、'.join(readers)}` 读取状态 {state}，"
                     f"完整条件 `{expression}`。")
    for gate in checks.get("replay_gates", ()):
        lines.append(f"- {_span(gate['versions'])}，《{gate['name']}》的解锁和完成都检查 `{gate['expression']}`。")
    for battle in checks.get("battles", ()):
        lines.append(f"- 主城委托和完成条件一致的样本　{_versions(battle['matching_city_condition'])}。"
                     f"其中还能对上战斗入口和关卡配置的样本　{_versions(battle['matching_configuration'])}。")
        for call in battle["calls"]:
            gates = [f"节点 {g['node']} 的交互回调" for g in call["interaction_gates"]]
            if call["macro_interaction"]:
                gates.append("对白宏内的交互")
            if gates:
                lines.append(f"- `{call['media']}` 前要经过{'和'.join(gates)}。")
    if story := checks.get("agent_story"):
        lines.extend([
            f"- 旧主城完成条件 `{story['completion']}` 和上篇回放条件 `{story['replay']}` "
            f"分别检查 `{story['end']}` 的状态 3。中、下篇检查的是另外两项任务。",
            "- 下面的对象、站位和交互来自 7 份主城样本。副主角一项未纳入当前父任务索引。",
        ])
        for step in story["tasks"]:
            title = escape(clean_text(step["target"], view.side).text)
            points = []
            for obj in step["objects"]:
                interactions = "、".join(a["name"] for a in obj["interactions"])
                points.append(f"`{obj['tag']}` 在 `{obj['position']}`" + (f"（{interactions}）" if interactions else ""))
            label = "副主角分支" if step["step"] == story["other"] else "上篇"
            lines.append(f"- {label} `{step['step']}` {title}　{'、'.join(points)}")
    for dest in checks.get("destinations", ()):
        flag = "启用落点" if dest["enabled"] else "未启用落点"
        lines.append(f"- 转场 `{dest['transition']}` 的位置名含本步编号，{flag}　{_versions(dest['versions'])}")
    if program := checks.get("program"):
        lines.extend([
            f"- 玩法与运行图 `{program['graph']}`，脚本 `{program['script']}`。"
            f"{_span(program['matching_graph_and_mode'])} 的 {len(program['matching_graph_and_mode'])} 份样本"
            "均指向同一张图。另一路使用 `407022`。",
            f"- 玩法表的区域列可核至 {program['matching_mode_area'][-1]}。两条路线合计 7 组、29 处对白的"
            f"署名和中文原文核对了 {_versions(program['matching_configuration'])}。",
            "- 节点 26 等待角色就绪，节点 38 播放第一段。结束后到节点 30 检查距离。"
            "节点 18 播放第二段，结束回调通往出口 22。",
        ])
    if other := checks.get("other_registration"):
        lines.append(f"- 另有 `{other['media']}`，缺少核对双视角所需的完整脚本。")
    for ref in checks.get("references", ()):
        record = resources[ref["media"]]
        category = {
            "city_call": "主城图调用", "level_call": "关卡内调用", "scene_context": "场景对照",
            "object_comparison": "共用对象或站位待核", "other_entry": "另一入口",
            "parallel_comparison": "平行任务", "chapter_comparison": "章节人工对照",
            "dialogue_comparison": "对白内容对照", "older_comparison": "旧目录对照", "agent_replay": "秘闻上篇回放",
            "rescue_replay": "搜救影片", "chapter_replay": "章节回放", "linked_replay": "关联录像带",
            "family_choice": "跨章交谈选项", "visit_memory": "信赖回忆",
            "detour_dialogue": "另一路委托的原文对照",
            "daily_context": "日程共用对白对照",
            "meeting_actor": "临街出口共用人物的交谈", "meeting_bubble": "未署名气泡对照",
            "historical_replay": "旧版解锁的回放", "battle_playlist": "旧战斗的战前列表",
            "shared_goal": "目标与站位相同的对白对照",
            "special_replay": "执照更新回放", "later_replay": "后一次通知", "previous_scene": "上一章末段",
        }[ref["category"]]
        samples = _versions(ref["matching_samples"]) or "未对上"
        lines.append(f"- {category} `{ref['media']}`，任务存在且登记和原文一致的样本　{samples}")
        if changed := record.get("changed_registration"):
            lines.append(f"  - {_span(list(changed))} 的 {len(changed)} 份登记使用过不同的脚本路径。")
        if versions := ref.get("matching_level_and_text"):
            lines.append(f"  - 委托的关卡和原文均能对上的样本　{_versions(versions)}。")
        if ref["category"] == "older_comparison":
            lines.extend(f"  - {line}" for line in _differences(record))
        if effect := record.get("effects", {}).get(view.side):
            if effect["kind"] == "choice":
                lines.append(f"  - 确认时写入局部变量 `{effect['local_variable']}`，未请求转场。")
                continue
            where = "、".join(map(str, effect["at"]))
            if effect["kind"] == "item":
                lines.append(f"  - 节点 `[{where}]` 展示物品 `{effect['item']}`。")
            else:
                lines.append(f"  - 节点 `[{where}]` 请求转场 `{effect['transition']}`。")
                if variable := effect.get("local_variable"):
                    lines.append(f"  - 继续和退出分别把 `{variable}` 写成 1 和 0。只核实到脚本局部变量。")
                if message := effect.get("message"):
                    lines.append(f"  - 转场前打开私信组 `{message['group']}`，之后还有同步节点。")
    return [*lines, "", "</details>", ""]


def _state_notes(key, checks, view):
    if key in (4025210, 4025212, 10020304):
        return ["[查看两条来信路线如何接到看电视和调查委托](#chapter3-replays)", ""]
    if key == 10020399 and checks.get("sleep"):
        return [
            "**第三章结束后**　这里检查《危楼夜寻踪》完成。"
            f"[卧室里的另一段休息选择](Chapter03-route-{view.side}.md#route-10020331)中，"
            "躺下后会播放过夜演出、查看空艇被劫持的帖子，再打开第三章旅程。旅程奖励检查的是休息目标。", "",
            "界面操作结束后，脚本请求的是楼梯口转场。另一个落点的名字含本步编号，两者共用同一条睡眠提示。"
            "这段脚本只请求楼梯口落点，不能证明直接进入下一次交谈。", "",
        ]
    if key == 10020400:
        return [
            "本步的直接后继是[谈执照更新](#history-4030102)。"
            "另有一项[音频提示](#history-10020332)检查两步的状态。", "",
        ]
    if key == 10020332 and checks.get("window"):
        return [
            "**独立提示**　[重建账号](#history-10020400)完成时满足开启条件，"
            "[执照交谈](#history-4030102)开始时满足结束条件。"
            "这项任务复用了第三章的音频目标文字，没有找到再次播放录音的调用。"
            "[对照回店交谈和漫画开场](#chapter3-replays)", "",
        ]
    if key == 4030102:
        tape = f"Tape20001-{view.side}.md"
        return [
            f"**第一次通知**　[《执照更新》]({tape}#entry-12220701-0)中，兄妹收到治安局的通知，决定去光映广场。"
            f"[出发前往治安局]({tape}#step-4030103)检查「幕间余韵」完成。"
            f"完成[前台办理]({tape}#step-4030104)能同时解锁前两节回放。", "",
            f"**再跑一趟**　[后来同名的交谈]({tape}#step-4030127)换了对象和站位，"
            f"[《作战继续》]({tape}#entry-12220704-0)提到业务办理顺利，仍需要再去一次治安局。"
            "这两段按回放位置对读，现场发起人仍待核对。", "",
        ]
    if pair := checks.get("same_description_next"):
        link = _track(view, [pair["step"]])
        if key == 10020256:
            return [
                f"**临街出口**　随后是{link}。两步共用兄妹的站位和任务说明，区域字段依次为 1 和 2。"
                "配置能区分两个目标，尚无证据说明需要两次交谈或两次移动。", "",
            ]
        if key == 10020252:
            return [
                f"**牧羊人换了站位**　这一步的对象在街边，随后{link}的对象在工作室。"
                "两步的说明相同，牧羊人的对象编号和初始姿态均有变化。", "",
            ]
        if key == 10020073:
            return [
                f"**两次进店提示**　这一项和[下一项](#history-{pair['step']})的目标和站位都相同。"
                "早期先检查改装店引导，后检查另一项进度。战斗邦布的旅程在两项进店目标中只读取后一项。"
                "[核对两个目标和旅程的变化](#garage-order)", "",
            ]
    if key in (10021109, 10021113) and (gates := checks.get("replay_gates")):
        names = "、".join(f"《{g['name']}》" for g in gates)
        return [
            f"**早期回放进度**　{_span(gates[0]['versions'])} 样本中，这一步完成后可解锁{names}。"
            f"1.4 起改由[另一项与六课交谈的任务](#history-10021202)统一检查。"
            f"[阅读录像带原文]({_branch(view, 10021202)})", "",
        ]
    if key == 10021202 and checks.get("replay_gates"):
        return [
            "**回放进度**　1.4 至 2.4 的样本在这里一起解锁《禁区调查》《神秘遭遇》《领航追击》。"
            "2.5 起，另一条路线中与六课的交谈也能满足条件。解锁时间无法确定现场播放时机。", "",
        ]
    if key in (10020261, 10020264) and checks.get("jump_without_node"):
        return [
            "**旅程记录**　1.7 至 2.4 的样本分别在这一步的状态 1 和状态 3 检查开启与完成。"
            "2.5 起只留下跳转编号，不能据此推断当前仍有旅程节点。", "",
        ]
    if key == 10020266 and checks.get("replay_gates"):
        return [
            "**《艺术源于生活》**　1.1 至 2.4 的样本把两段影片的回放解锁都挂在旧工地目标之后。"
            "2.5 起保留旧目录，新的解锁条件改查另一条搜救任务的末步。", "",
            "从内容看，《满足客户期待》中铃决定独自去找供货商，适合对照失联前的经过。"
            "《回家》中兄妹谈到从空洞回来和遗失的影片。下面按目录分开展示，不能当成两段连续播放。", "",
        ]
    if key == 10020283 and (opening := checks.get("openings")):
        return [
            f"**开场改词**　{_versions(opening['exam'])} 的原文先问考试是否完成。"
            "1.4 起改成询问主角在找什么，同期前一步也取消了对第二次晋升试炼的直接完成检查。", "",
        ]
    if key == 10020284:
        return [
            "**车库里的电话**　18 号说家人去了车库，间章首段回放《市民业务》从车库通话开始，"
            "接着谈到去治安局领驾照。原文已在正文中收录。"
            f"[阅读车库原文](Chapter025-route-{view.side}.md#route-4025102)", "",
        ]
    if key == 10020285:
        return [
            "**三个进度检查**　旅程节点读取这一步的状态 1，光映广场传送入口读取状态 3。"
            "间章「非常任务」的开启条件则检查整个第二章幕间完成。站位名也含有间章开头的任务编号，"
            "但两章之间没有直接的任务后继。", "",
        ]
    if key == 10021139 and checks.get("teleports"):
        return [
            "**哨站入口**　早期传送入口读取此步完成。2.5 起，完成另一条路线中与罗兰的交接也满足入口条件。"
            "两条路线里的交谈不应接连播放。", "",
        ]
    if key in (10020045, 10020186, 10020190, 10020237) and checks.get("teleports"):
        return [
            "**传送条件有变**　旧入口曾检查这一项任务完成。2.5 起改为检查第一次声望晋升，"
            "部分入口还要满足等级要求。传送可用不代表已经播放了交谈。", "",
        ]
    return []


def _catalog_notes(key, checks):
    if checks.get("agent_story"):
        return [
            "**《洞中谍》上篇 · 绯红邀约**　1.1 至 2.4 的样本要求完成 11 号上篇最后一次与家人的交谈。"
            "这和上篇回放的解锁进度一致。2.5 起，幕间的这项检查已改掉。", "",
            "查看牧羊人的私信 → 去车库见委托人 → 进入工作室 → 与家人聊委托 → 完成《以真乱假》 → 再和家人谈谈。", "",
            "两个“回录像店”目标中，第一个指向入口，第二个才指向兄妹。车库会面另接一项副主角对话，"
            "没有查到它和返回工作室的先后关系。下面七段按回放目录排列，不能据此指定现场触发点。", "",
        ]
    if checks.get("agent_menu"):
        note = {
            10020151: "入口表一直保留对这一步的引用，实际检查进度的另有字段。",
            10021121: "1.1 至 2.4 的入口表检查这一步完成，与影像档案架引导检查的进度相同。"
                      "2.5 改查[搜救后和家人交谈](#history-10020280)。",
            10020280: "2.5 入口表检查这一步完成。2.6 起该表不再列这一条件，后续开放时机待核实。",
        }[key]
        return [f"**[《洞中谍》上篇](#history-10020146)**　{note}", ""]
    if key == 10020232:
        return [
            "**委托内容**　同一个牧羊人对象出现在三项第一季主城任务里。这里提及的委托与"
            "[下一步的完成条件](#history-10020203)都指向《小小大失控》。旧目录中的对话在各条分支上"
            "都会谈到清理废弃建材，接单后请求转场。该转场未指定落点，无法确认直接进入关卡。", "",
        ]
    if key == 10020301:
        return [
            "**同一段对白改过词**　1.1、1.3 是手机振动，主角准备查看新消息。"
            "1.4 起改为清早找家人。任务的目标和说明也同步改动。"
            "这段话只说打算去问，和[试炼目标之后向 18 号打听去向](#history-10020283)分开。", "",
        ]
    return []


def _joins(view, key, checks):
    if not checks.get("joins"):
        return []
    rows = []
    for group in checks["joins"]:
        sources = []
        for item in group["sources"]:
            k = item["step"]
            title = _title(view, k)
            if item["levels"] and item["levels"][0] > 1:
                title = f"达到 {item['levels'][0]} 级" + ("并满足附加条件" if "&" in item["completion"] else "")
            elif k == 10020301 and group["versions"][0] == "1.1":
                title = "查看情报商的私信"
            elif k in (10020302, 10020275) and item["levels"] == [1]:
                title = "原等级目标（条件已改为 1）"
            sources.append(f"[{title}](#history-{k})")
        rows.append(f"- {_span(group['versions'])}　" + "、".join(sources))
    note = "表中没有规定两项前置彼此的先后，也没有给出选择规则。"
    if key == 10020243:
        note += "2.5 样本里这两项改指[查看牧羊人的信息](#history-10021183)，本步则接在[查看晋升信息](#history-10021184)之后。"
    return ["**并列前置**　" + note, "", *rows, ""]


def _search(view, comparison, link):
    main, other = comparison["main"], comparison["separate"]
    start = escape(comparison["first_line"]["text"])
    previous = escape(main["preceding_line"]["text"])
    prompt = escape(other["preceding_line"]["text"])
    reply = escape(main["following_line"]["text"])
    chapter = f"Chapter070-{view.side}.md"
    return [
        f"两条路线都能听到「{start}」，可以看前后两句来区分。", "",
        f"- [主线「寻找塞蕾娜」]({chapter}#step-{main['step']})经过两处地点。前一段以塞蕾娜的「{previous}」"
        f"收尾。到第二处后播放共用对白，接着她又问「{reply}」。下一步是[去仓库看看]({chapter}#step-{main['next_step']})。",
        f"- [独立任务「继续寻找塞蕾娜」]({link})直接指向第二处。雨果说完「{prompt}」，"
        "等水平距离小于 4 才播放共用对白。这段结束后脚本退出。", "",
        "独立任务没有登记前置或后续，进入方式仍未确定。镜头检查和对白分开进行，"
        "无法据此断言塞蕾娜会先现身再说话。", "",
    ]


def _body(view, row, resources, settings, scripts):
    key = row["step"]
    checks = row.get("playback", {})
    lines = []
    if row["boundary"]:
        lines.extend([f"[正文中的相邻任务]({row['chapter']}-{view.side}.md#step-{key})", ""])
    else:
        link = _branch(view, key)
        if program := checks.get("program"):
            lines.extend(_search(view, program["comparison"], link))
        elif checks.get("battles"):
            for battle in checks["battles"]:
                calls = battle["calls"]
                count = sum(c["interaction"] for c in calls)
                lines.extend([
                    f"**关卡内调用已核实**　这一项检查委托完成。关卡中有 {len(calls)} 处对白调用，"
                    f"其中 {count} 处要等玩家交互。", "",
                    f"[查看关卡对白和交互顺序]({link})", "",
                ])
        else:
            names = []
            for ref in checks.get("references", ()):
                if ref["category"] == "scene_context":
                    names.append("场景原文")
                if ref["category"] == "chapter_comparison":
                    names.append(ref["note"])
            if checks.get("visit"):
                names.append("查看三步目标与回忆原文")
            label = "、".join(names) or "目标与触发依据"
            lines.extend([f"[{label}]({link})", ""])
    if checks.get("other_registration"):
        lines.extend(["牧羊人介绍委托另有一套登记，两套同时存在。现有材料不足以判断用哪一套，不能连续播放。", ""])
    if checks.get("street_meeting"):
        lines.extend(["[对照临街出口的约定、进货选项与午饭后找铃的线索](#street-meeting)", ""])
    lines.extend(_joins(view, key, checks))
    lines.extend(_state_notes(key, checks, view))
    lines.extend(_catalog_notes(key, checks))
    lines.extend(level_summary(key, checks))
    lines.extend(contact_notes(view, row, scripts, _track))
    lines.extend(guide_links(key, checks))
    lines.extend(city_summary(key, checks, view))
    if entries := checks.get("independent_entries"):
        links = " · ".join(f"[{r['name']}](#detour-{r['root']})" for r in entries)
        lines.extend([f"另有独立委托检查这一目标的状态　{links}", ""])
    if key in (10021142, 10021131, 10020280, 10020266, 10021183, 4025201):
        lines.extend(["[对照牧羊人私信及其他任务的入口变化](#state-changes)", ""])
    for level in checks.get("level_routes", ()):
        versions = level["versions"]
        if versions["required"]:
            lines.extend([f"{_versions(versions['required'])} 样本要求这项委托达到完成状态。", ""])
        if versions["alternative"]:
            lines.extend([f"{_versions(versions['alternative'])} 样本允许满足另一项条件，完成这项委托只是其中一种方式。", ""])
        only = [v for v in versions["listed"] if v not in versions["required"] + versions["alternative"]]
        if only:
            lines.extend([f"{_versions(only)} 样本仍列出委托，完成条件没有直接检查这项委托的状态。", ""])
    # Keep the optional loading text next to the lines it interrupts.
    # This is a reading aid only. No transition is inserted into either script.
    if key != 10021139:
        lines.extend(_transition_notes(settings, view, key))
    for ref in checks.get("references", ()):
        if ref["category"] == "family_choice":
            fact = ref["comparison"]
            role = fact["routes"][view.side]
            lines.extend([
                f"**跨章对照**　第二章一段待定位交谈里，{role['name']}问现在有没有时间。"
                "出场、视线和说话人均与这里的任务对象吻合。两个对象在任务表中只归本步。", "",
                "选择有时间并确认才请求转场，直接推迟或取消都会走另一条分支。转场没有指定落点。"
                "第二章开启检查整个幕间完成，开场回放也有相近的问话，不能把两次开场连读。", "",
                f"[阅读交谈和选项]({fact['page']}-{view.side}.md#{fact['anchor']}) · "
                f"[对照《我们谈谈》和《收支问题》](Chapter02-route-{view.side}.md#route-10020204)", "",
            ])
        if ref["category"] == "older_comparison":
            lines.extend([f"**旧目录对照**　{ref['note']} [阅读原文](older-{view.side}.md#{ref['anchor']})", ""])
        if ref["category"] in ("dialogue_comparison", "parallel_comparison", "rescue_replay", "agent_replay"):
            lines.extend(_scene(view, ref, resources[ref["media"]]))
            if key == 10021139 and ref["media"] == "perform:3020084":
                lines.extend(_transition_notes(settings, view, key))
    lines.extend(_details(view, row, resources, scripts))
    return lines


def _journey_notes(source, tasks, view):
    if not source.get("journey_tracks"):
        return []
    lines = [
        '<a id="journey-order"></a>', "", "## 跨章进度与旅程顺序", "",
        "早期旅程将两次搜救排在《小小大失控》之前。第二章奖励之后依次是区域巡防、音像店、恶名狩猎，"
        "再到去光映广场的约定。1.7 样本把区域巡防称为「定期清剿」。", "",
        "2.5 起有些教学移到了第二章之前，两次搜救只留下跳转。"
        "下方按旅程表的后继逐项排列。链接指向节点检查的任务，重复的链接只表示多处读取同一进度。", "",
    ]
    for track in source["journey_tracks"]:
        latest = next(reversed(track["titles"]))
        titles = track["titles"][latest]
        lines.extend([f"<details><summary>{_span(track['versions'])} 样本 · {len(track['nodes'])} 个节点"
                      f" · 沿用 {latest} 的名称</summary>", ""])
        for i, row in enumerate(track["nodes"], 1):
            title = escape(titles[row["title_key"]])
            if row["steps"]:
                title += "　" + "、".join(_track(view, [k]) for k in row["steps"])
            lines.append(f"{i}. {title}")
        lines.extend(["", "</details>", ""])
    lines.extend([
        "<details><summary>哪些步骤会检查上一段的整体进度</summary>", "",
        "下列条件读取整个父任务的状态 3。它们无法确定最后一场交谈与下一章第一场演出的衔接方式。", "",
    ])
    for check in source["parent_reads"]:
        reader = check["reader"]
        parent = check["parent"]
        link = f"#history-{reader}" if reader in tasks else f"{check['chapter']}-{view.side}.md#step-{reader}"
        title = view.quests[parent].get("name") or view.title(parent)
        action = "开启" if check["phase"] == "activation" else "完成"
        lines.append(f"- [{_title(view, reader)}]({link})的{action}条件检查《{title}》完成"
                     f"　{_span(check['versions'])}")
    return [*lines, "", "</details>", ""]


def _street_meeting(view, source, tasks, resources):
    meeting = source["street_meeting"]
    steps = meeting["steps"]
    role = meeting["routes"][view.side]
    lines = [
        '<a id="street-meeting"></a>', "", "## 临街出口的进货约定与午饭后找铃", "",
        "兄妹约好在临街出口会合，一起去找塔维斯介绍的供货商。后来哲去拉面店找铃时，"
        "任务说明提到的已经是**吃过午饭再一起出发**的约定。", "",
        _track(view, steps[:3]), "", _track(view, steps[3:]), "",
        "### 兄妹约在哪里碰面", "",
        f"在这个视角里，{role['name']}说要先收拾店面，稍后在临街出口集合。"
        "这段交谈的最后两句与[商讨进货时的短对话](#history-10020253)相同，两份原文放在一起对照。", "",
    ]
    first, second = meeting["shared_targets"]
    refs = [r for r in tasks[first]["playback"]["references"] if r["category"] == "meeting_actor"]
    plan, arrival = refs
    lines.extend(_scene(view, dict(plan, note="收拾店面，约好稍后见"), resources[plan["media"]]))
    lines.extend([
        "### 会合后怎么去进货", "",
        "问“为什么你动作比我快？”会听到对方解释为什么先到。只有问“接下来怎么安排？”才会听到进货计划。"
        "先搭公共交通去最近的供货商那里，回来吃午饭，下午再跑剩下几家。两条分支都回到是否现在出发的问话。", "",
    ])
    lines.extend(_scene(view, dict(arrival, note="碰面后商量出发"), resources[arrival["media"]]))
    lines.extend([
        f"[{_title(view, first)}](#history-{first})和[{_title(view, second)}](#history-{second})"
        "共用兄妹的站位。两段交谈的出场人物和发言人都与这对任务对象相符，"
        "但无法确定哪一步播放哪一段，选择出发后也没有指向下一段的跳转。", "",
        "### 午饭后为什么要找铃", "",
        "两项临街出口目标之后，先是牧羊人来找店长，接着才是去拉面店找铃。"
        "乔普师傅看到录像店的车开出六分街，起初以为兄妹一起走了。"
        "他说铃往大桥方向去了，下一步的任务说明才明确写到铃已经独自出发。", "",
        "乔普师傅的交互入口写着“拉面店”。店里另有午间问候、点餐和用餐动作，"
        "还没有证据表明必须吃一碗面才能问到铃的去向。", "",
        f"[读乔普师傅的原话]({_branch(view, 10020257)}) · [查看再去临街出口的原因]({_branch(view, 10020259)})", "",
        "**相关的街头提示**　气泡没有写明发言人。以下按内容归类，实际出现时机未确定。", "",
    ])
    groups = defaultdict(list)
    for cue in meeting["bubbles"]:
        scene = resources[cue["media"]]["scene"]
        scene.setdefault("lines", {})[view.side] = routed_lines(view, scene)
        row, = scene["lines"][view.side]
        groups[cue["role"]].append(f"“{row['text']}”" + ("" if cue["timing_verified"] else "（时长未知）"))
    for key, title in (("reminder", "提醒去临街出口"), ("call", "招呼对方"), ("lunch", "午餐时间")):
        lines.append(f"- {title}　{'、'.join(groups[key])}")
    return [*lines, ""]


def guide_reading(records):
    return guide_page(records, _span)


def history_page(records, labels, view, *, phone=None):
    source = records[0]
    city = source["city_history"]
    tasks = {r["step"]: r for r in records if r["record_type"] == "task"}
    resources = {r["media"]: r for r in records if r["record_type"] == "resource"}
    intervals = [r for r in records if r["record_type"] == "interval"]
    paths = [r for r in records if r["record_type"] == "path"]
    name, other = ("铃", "M") if view.side == "F" else ("哲", "F")
    nav = (f"[总目录](README.md) · [切换主角](season-history-{other}.md) · "
           f"[当前任务分支](season-branches-{view.side}.md) · [逐版本依据](season-history.jsonl)")
    lines = [
        f"# 第一季旧版任务与演出 · {name}视角", "", nav, "",
        "**有直接调用的段落**　[寻找塞蕾娜](#history-4070206) · "
        "[第一次搜救](#history-10020261) · [第二次搜救](#history-10020264)", "",
        "**支线衔接**　[《洞中谍》上篇](#history-10020146) · [牧羊人的建材委托](#history-10020232) · "
        "[零号空洞考核](#assessment) · [同名委托与关卡](#battle-entries) · "
        "[临街出口的进货约定](#street-meeting) · [两次搜救](#rescue-order) · "
        + ("[两个版本的搜救路线](#rescue-versions) · " if "samples" in source["rescue_route"] else "")
        + ("[塔维斯的私信](#rescue-letter) · " if "return_letter" in source["rescue_route"] else "")
        + ("[牧羊人和月城柳的私信](#isolated-letters) · " if source.get("isolated_letters") else "")
        + "[第三章回放顺序](#chapter3-replays) · "
        "[两次找家人](#history-10020301) · [安比的邀约](#history-4025206) · "
        "[八个凌晨目标](#night-order) · [店铺与哨站](#city-entries) · [界面提示](season-guides.md) · [两次晋升](#rank-steps) · "
        "[六项独立委托](#independent) · [任务前置变化](#state-changes)", "",
        "主城脚本能确认交谈内部的选择和回调。关卡里的对白可能需要玩家主动交互。"
        "其余段落按历史任务前后关系整理，展开可看当前版本的台词，不能据此确定旧版实际播放了每一句。", "",
        "　·　".join(f"[{a['title']}](#arc-{a['name']})" for a in intervals), "",
        *(["[对照跨章进度与旅程顺序](#journey-order)", ""] if source.get("journey_tracks") else []),
        "## 重点段落", "",
    ]
    order = [4070206]
    for arc in intervals:
        lines.extend([f'<a id="arc-{arc["name"]}"></a>', "", f"### {arc['title']}", "", arc["note"], ""])
        for path in arc["paths"]:
            keys = path["steps"]
            order.extend(keys)
            lines.extend([f"**{_versions(path['versions'])}**　{len(keys)} 个任务目标", ""])
            for start in range(0, len(keys), 5):
                lines.extend([_track(view, keys[start:start + 5]), ""])
        if arc["sources"]:
            links = " · ".join(f"[流程对照 {i}]({url})" for i, url in enumerate(arc["sources"], 1))
            lines.extend([f"{links}　公开攻略仅供辨认剧情先后。", ""])
    lines.extend(_street_meeting(view, source, tasks, resources))
    if anby := source.get("anby_history"):
        current = next((g["data"] for g in anby if "2.5" in g["versions"]), anby[-1]["data"])
        progress = current["progress"]
        lines.extend([
            "## 安比事件的配置核对", "",
            "安比的三个连续目标属于独立父任务，顺序是打招呼 → 聊正事 → 打断沉思。"
            "同名的幕间步骤「打断安比的沉思」没有父任务、没有对象，也没有后继，不能当成会面末步的第二次交互。", "",
            "杂货店旁的《汉堡的究极定义》使用另一组父任务和对象。它读取会面完成状态，"
            "完成条件是一个未解释的 `3123` 条件。现有表没有证明这个数值对应时段或玩家动作。", "",
            f"2.5 起伙伴入口条件为 `{progress['partner']}`。另一条《安比的拜访》入口接受"
            f"`{progress['alternative']['expression']}`，即 `225070103` 完成或 `4025209` 开始。", "",
            "信赖事件教学页读取杂货店任务 `20500212` 的状态 3。代理人邀约页读取回家交谈 `4025209` 的状态 3。"
            "这些读取关系用于解释界面开放条件，不等同于对白调用。", "",
        ])
    lines.extend(rescue_notes(view, source, tasks, _span))
    lines.extend(level_notes(view, source, _track, _span))
    lines.extend(isolated_notes(view, source, _span))
    lines.extend(chapter3_notes(view, source, _span))
    lines.extend(city_notes(view, source, _track, _span))
    lines.extend(detour_notes(view, source, _title, phone))
    lines.extend(_journey_notes(source, tasks, view))
    lines.extend([
        "## 版本范围", "",
        f"共 {len(tasks) - len(source['boundary'])} 个正文外任务，另列 {len(source['boundary'])} 个相邻步骤。"
        f"中文原文样本为 {_versions(source['counts'])}。"
        f"另按 {len(source['snapshots'])} 份任务、条件、回放、秘闻入口与传送表，"
        f"以及 {len(source['journey_samples'])} 份旅程表核对进度。"
        "3.4 的前后关系与 2.5 基线相同。历史资料来自固定版本的公开数据镜像。", "",
        f"各版本合计检查 {city['task_rows']:,} 条主城任务记录。当前 {city['targeted']} 步列有目标对象，"
        f"涉及 {city['objects']} 个对象和 {city['poses']} 种初始姿态。另有 {city['steps'] - city['targeted']} 步"
        f"没有列出目标对象。{len(city['graphs'])} 份运行图表中，仅「继续寻找塞蕾娜」能直接对上路线外步骤。"
        "登记相同只能确认配置沿用，无法证明旧版现场播放过哪段对白。", "",
        "<details><summary>展开各版本变化和其余连续任务</summary>", "",
    ])
    for change in source["changes"]:
        lines.append(f"- {change['from']} → {change['to']}　新增 {len(change['appeared'])} 步，"
                     f"移除 {len(change['absent'])} 步，{len(change['changed']['completion'])} 步变更完成条件。")
    shown = {tuple(p["steps"]) for arc in intervals for p in arc["paths"]}
    for path in paths:
        if tuple(path["steps"]) not in shown:
            lines.append(f"- {_versions(path['versions'])}　{_track(view, path['steps'])}")
    lines.extend(["", "</details>", "", "## 逐步核对", ""])
    by_chapter = defaultdict(list)
    for key in dict.fromkeys([*order, *tasks]):
        by_chapter[tasks[key]["chapter"]].append(key)
    for chapter, keys in by_chapter.items():
        lines.extend([f"### {labels[chapter]}", ""])
        for key in keys:
            lines.extend([f'<a id="history-{key}"></a>', "", f"#### {_title(view, key)}", ""])
            lines.extend(_body(view, tasks[key], resources, source.get("transition_configurations", {}),
                               source["message_scripts"]))
    return "\n".join([*lines, nav, ""])


def history_jsonl(records):
    return "\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in records)
