"""Render the season's other paths without interleaving them with the main reading."""

from __future__ import annotations

from collections import defaultdict
from html import escape

from zzz_story.clean import clean_text
from zzz_story.playback.branch_outpost import outpost_text
from zzz_story.playback.branch_view import (
    branch_details,
    branch_notes,
    family_note,
    level_text,
    promotion_dialogue,
)
from zzz_story.playback.city_cue_view import cue_text
from zzz_story.playback.city_goals import goal_note
from zzz_story.playback.city_route import sibling_targets
from zzz_story.playback.epilogue_reading import routed_lines
from zzz_story.playback.level_triggers import trigger_text
from zzz_story.playback.partner_visit_view import meeting_text
from zzz_story.playback.preview import _literal, letter_text
from zzz_story.playback.tutorials import available_guides, tutorial_text


def _task_link(view, tasks, key):
    title = view.title(key).replace("[", "［").replace("]", "］")
    return f"[{title}]({tasks[key]['chapter']}-{view.side}.md#step-{key})"


def _name(view, key):
    row = view.quests.get(key)
    if not row:
        return f"任务 {key}"
    return row.get("name") or view.title(key)


def _condition_notes(view, task):
    if window := task.get("window"):
        yield (
            f"完成「{view.title(window['after'])}」后满足开启条件，"
            f"「{view.title(window['active'])}」开始时满足结束条件。两步之间原有的直接连接保留。"
        )
    else:
        rule = task.get("activation", {})
        if rule.get("logic") == "single" and len(rule["terms"]) == 1:
            term = rule["terms"][0]
            if term.get("kind") == 3014 and term.get("state") == 3:
                yield f"开启条件要求先完成《{_name(view, term['quest'])}》。"
    if pair := task.get("paired_check"):
        previous = view.title(pair["previous"])
        if pair["kind"] == "letter":
            yield f"完成「{previous}」后，这组私信满足开放条件。本步检查同一组私信的进度。"
        elif pair["kind"] == "guide":
            yield f"完成「{previous}」后可开启下方引导。本步检查这组引导的进度。"
        elif pair["kind"] == "quest":
            name = _name(view, pair["quest"])
            paths = [
                view.index.steps[a["gate"]["step"]]["parent_name"]
                for a in pair["alternatives"] if a["next"] != pair["step"]
            ]
            yield f"完成上一步后可开启《{name}》，本步要求完成这项任务。"
            if paths:
                other = "、".join(f"《{p}》" for p in paths)
                yield f"{other}也能开启同一项任务。两条路线分别检查进度，没有证据表明需要连续完成两次。"
    if path := task.get("commission_path"):
        steps = path["steps"]
        between = " → ".join(view.title(k) for k in steps[1:])
        yield f"本步提到《{_name(view, path['mission'])}》，后续按任务链读到“{between}”时检查委托是否完成。"
    else:
        for ref in task.get("mentions", ()):
            yield f"本步提到《{_name(view, ref['mission'])}》，完成检查在“{view.title(ref['step'])}”。"
    if task.get("tutorial"):
        for key in task.get("city_references", {}).get("listed", ()):
            if key in view.quests and view.quests[key]["kind"] == 3:
                yield f"本步提到《{_name(view, key)}》，没有要求通关这项委托。"
    for link in task.get("commissions", ()):
        if "mission" not in link:
            continue
        name = _name(view, link["mission"])
        if link["by_completion"]:
            rule = task["completion"]
            if rule.get("logic") == "single" and rule.get("expression") == str(link["condition"]):
                yield f"完成条件要求通过委托《{name}》。"
        else:
            yield f"目标配置列出了《{name}》，本步未直接检查这项委托是否完成。"
    for point in task.get("journey_milestones", ()):
        if point.get("activation", {}).get("quest") == point.get("completion", {}).get("quest") == task["step"]:
            yield "任务地图的开启和完成条件分别检查本步是否已开始、是否已完成。"
    if task["available_letters"]:
        yield "本步进行期间可收到相关私信，完成条件没有要求阅读它。"
    posts = defaultdict(list)
    for item in task.get("interface_checks", ()):
        for check in item["completion_checks"]:
            if check["same_activation"] and item["source"] == "InterknotConfig" and item.get("title"):
                step = view.index.steps[check["step"]]
                if name := step.get("parent_name"):
                    posts[name].append(_literal(item["title"]))
    for name, titles in posts.items():
        names = "、".join(f"“{t}”" for t in titles)
        yield f"《{name}》有对应的阅帖步骤。帖子和各自的步骤共用开启条件，涉及{names}。"


def _audit(view, tasks, task, link):
    detail = list(branch_details(task))
    if (history := task.get("history")) and not history.get("comparisons"):
        detail.append(f"[旧版任务和演出对照]({history['links'][view.side]})")
    for match in task.get("context_evidence", ()):
        for op in match["actions"]:
            if op["action"] == "actor_exit":
                detail.append(
                    f"站位 `{op['position']}` 标有本步编号。切场节点 `{op['at']}` 隐藏 `{op['hidden']['tag']}`，"
                    f"显示 `{op['value']}`。两人在同一区域，坐标相距 {op['distance']}。"
                )
    if pair := task.get("paired_check"):
        detail.append(
            f"相邻步骤 `{pair['previous']} → {pair['step']}`，关联条件 `{pair['gate']['id']}`，"
            f"完成条件 `{pair['completion']['id']}`。"
        )
    for point in task.get("checkpoints", ()):
        detail.append(f"检查点组 `{point['id']}` 第 {point['position']} 项，共 {point['total']} 项。只表示表内位置。")
    for near in task.get("checkpoint_neighbors", ()):
        where = "前方" if near["direction"] == "previous" else "后方"
        detail.append(f"表内{where}相距 {near['delta']} 项　{_task_link(view, tasks, near['step'])}")
    for edge in task.get("related_goals", ()):
        detail.append(f"对照 {_task_link(view, tasks, edge['peer'])}　{goal_note(edge)}")
    for peer in task.get("parallel_tasks", ()):
        same = "目标对象相同" if peer["same_targets"] else "目标对象不同"
        check = "完成条件相同" if peer["same_completion"] else "完成条件不同"
        note = "两边的下一步也共用原文。" if peer.get("next") else ""
        detail.append(f"《{peer['parent_name']}》的步骤 `{peer['peer']}` 共用原文。{same}，{check}。{note}")
    if difference := task.get("parallel_difference"):
        detail.extend(_parallel_links(difference, link))
    for jump in task.get("jump_only", ()):
        detail.append(f"地图跳转 `{jump}` 指向本步，缺少对应地图节点的开启和完成条件。")
    sources = {"NewbieGroup": "引导", "MessageGroupConfig": "私信", "InterknotConfig": "绳网帖"}
    groups = defaultdict(list)
    for gate in task.get("interface_checks", ()):
        groups[gate["source"], gate["rule"]["expression"], gate["rule"]["logic"]].append(gate["reader"])
    for (source, expr, logic), ids in groups.items():
        label = {"all": "需全部满足", "any": "满足任一项即可", "single": "单项检查"}[logic]
        detail.append(f"{sources[source]} `{'、'.join(map(str, ids))}` 的条件引用本步，{label} `{expr}`。")
    for row in task["city_script_order"]:
        detail.append(f"主城脚本 `{row['script']}`，图 `{row['graph']}`。")
        for cue in row["calls"]:
            detail.append(f"节点 `{cue['node']}` 调用 `{'、'.join(cue['media'])}`。")
        detail.extend(f"节点 `{a}` 结束后才能到达 `{b}`。" for a, b in row["precedes"])
    phases = {"activation": "开启", "completion": "完成"}
    for term in task["state_evidence"]["terms"]:
        # A bare threshold whose numeric value is unavailable is retained in
        # JSON, without repeating it in the middle of the story.
        if term.get("arguments"):
            detail.append(f"{phases[term['side']]}条件 `{term['id']}` 检查 `{term['arguments']}`。")
    mixed = set()
    for read in task["state_readers"]:
        owner = "地图节点" if read["source"] == "journey" else "任务"
        if read.get("mixed"):
            match = (read["reader"], read["field"], read["id"])
            if match in mixed:
                continue
            mixed.add(match)
            places = [str(i + 1) for i, t in enumerate(read["rule"]["terms"]) if t["id"] == read["id"]]
            logic = f"第{'、'.join(places)}项引用，未推断混合条件的优先级"
        else:
            logic = {"single": "单项", "all": "需全部满足", "any": "任选一项"}[read["rule"]["logic"]]
        state = {1: "进行中", 3: "已完成"}.get(read["state"]) if read["kind"] == 3014 else None
        label = state or f"状态 {read['state']}（类型 {read['kind']}，含义未定）"
        detail.append(
            f"{owner} `{read['reader']}` 的{phases[read['field']]}条件检查本步{label}，"
            f"{logic} `{read['rule']['expression']}`。"
        )
    detail.extend(_object_checks(view.side, task, link))
    if not detail:
        return []
    return ["<details><summary>核对条件与来源</summary>", "", *(f"- {s}" for s in detail), "", "</details>", ""]


def _parallel_links(difference, link):
    """Both the intermediate steps and destination_previous belong to this route."""
    destination = difference["steps"][1]
    if difference["relation"] == "intervening_steps":
        yield "本线到达下一个共用目标前的步骤　" + " → ".join(map(link, difference["between"]))
    elif difference["relation"] == "separate_chains":
        previous = difference["destination_previous"]
        if previous:
            yield f"本线的另一段任务　{'、'.join(map(link, previous))} → {link(destination)}"
        else:
            yield f"本线的另一段任务从{link(destination)}开始。"


def _object_checks(side, task, link):
    shared = set()
    for candidate in task.get("perform_candidates", ()):
        proof = candidate["routes"][side]
        obj = next(o for o in candidate["objects"] if o["tag"] == proof["tag"])
        actor = obj.get("name") or "目标对象"
        where = obj["position"]
        if candidate["in_reading"]:
            reason = "正文另有收录"
        elif candidate["other_context"]:
            peers = "、".join(map(link, candidate["other_context"]))
            reason = f"更直接的场景线索见{peers}"
        elif candidate["reason"] == "position_conflict":
            reason = "站位名称标注的是其他任务"
        elif len(obj["owners"]) > 1:
            reason = f"有 {len(obj['owners'])} 个任务使用这个对象"
        else:
            reason = "未见发起交谈的调用"
        line = (
            f"对象对照　{actor} `{obj['tag']}` 在 `{candidate['media']}` 中有动作记录，"
            f"站位 `{where}`。{reason}，不据此安排播放。"
        )
        if candidate["reason"] == "shared_object" and obj["tag"] not in shared:
            shared.add(obj["tag"])
            peers = [peer for peer in obj["outside_owners"] if peer != task["step"]]
            if peers:
                line += "其他共用对象的目标包括" + "、".join(map(link, peers)) + "。"
        yield line


def _dialogue(view, scene):
    scene.setdefault("lines", {})[view.side] = routed_lines(view, scene)
    return view.dialogue(scene["media"], label=None)


def _replay(view, tape):
    name = tape["tape"]["name"]
    paths = tape["return_points"]["paths"]
    routes = "、".join(f"《{view.index.steps[p['after']]['parent_name']}》" for p in paths)
    episodes = tape["episodes"]
    names = " → ".join(e["name"] for e in episodes)
    lines = [
        f"**关联回放《{name}》**　{names}", "",
        f"{routes}都能开启同一项考核。任一路线通过考核并完成与六课交谈的步骤，"
        "就满足整盘回放的解锁条件。各段按录像带目录排列，实际播放时机待核实。", "",
        f"<details><summary>展开《{escape(name)}》的回放原文</summary>", "",
    ]
    for i, episode in enumerate(episodes, 1):
        lines.extend([f"**{i}. {episode['name']}**", ""])
        for item in episode["entries"]:
            title = item["entry"].get("name") or "未命名条目"
            label = " · 影片" if item["kind"] == "Video" else ""
            lines.extend([f"*{title}{label}*", ""])
            if scene := item.get("scene"):
                lines.extend(_dialogue(view, scene))
            else:
                lines.extend(["*目录保留了这个位置，未关联到演出。*", ""])
    return [*lines, "</details>", ""]


def _body(view, task):
    side = view.side
    lines = []
    quest = view.quests[task["step"]]
    if text := clean_text(quest.get("description", ""), side).text.strip():
        task.setdefault("objective_text", {})[side] = {"source_key": quest["description_key"], "text": text}
        if " ".join(text.split()) != " ".join(view.title(task["step"]).split()):
            lines.extend(["> " + _literal(text).replace("\n", "\n> "), ""])
    if shared := task.get("shared_scene"):
        lines.extend([
            f"这一步与正文的「{view.title(shared['main_step'])}」共用片段，无法确定两步的先后。", "",
        ])
    for note in (*_condition_notes(view, task), *branch_notes(view, task)):
        lines.extend([note, ""])
    for tape in task.get("related_tapes", ()):
        lines.extend(_replay(view, tape))
    if entries := task.get("alternate_entries"):
        first = entries[0]["facts"]["other_entry"]
        name = view.index.steps[first["step"]]["parent_name"]
        lines.extend([
            f"**另一条路线的开场**　《{name}》先安排“{view.title(first['step'])}”，接着才是与牧羊人交谈。",
            "以下对白都使用该入口的站位，选用条件未知，不按编号连读。", "",
        ])
        for scene in entries:
            action = scene["facts"]["other_entry"]["action"]
            role = action["roles"][side]
            opening = _literal(view.lines[role["first"]["line"]]["text"])
            lines.extend([
                f"<details><summary>{role['first']['name']} · {opening}</summary>", "",
                f"切场时设置玩家位置 `{action['position']}`，显示三名角色。下一句由{role['reply']['name']}说出。", "",
                *_dialogue(view, scene), "</details>", "",
            ])
    if comparisons := task.get("review_comparisons"):
        lines.extend([
            "[安比的困扰 · 跨章对照](city-choices.md#anby-visit)　对应的对白收在第二章间章。"
            "以下按情节对读，具体触发步骤待核实。", "",
        ])
        for scene in comparisons:
            note = scene["facts"]["manual_review"]
            lines.extend([
                f"<details><summary>{escape(note['title'])}</summary>", "",
                f"[转到第二章间章原文]({note['links'][side]})", "",
                *_dialogue(view, scene), "</details>", "",
            ])
    for script in task["city_script_order"]:
        lines.extend(["**主城对白**", ""])
        if script["order"] in ("partial", "unordered"):
            lines.extend(["*以下片段只确认了各自的触发条件，完整先后待核实。*", ""])
        for call in script["calls"]:
            lines.extend(f"*{note}*\n" for note in cue_text(call))
            for scene in call["scenes"]:
                lines.extend(_dialogue(view, scene))
            if call.get("script_exit"):
                lines.extend(["*本段结束后脚本退出。任务何时结算仍待核实。*", ""])
    if order := task.get("family_order"):
        lines.extend([family_note(order, side), ""])
    for scene in task["context_scenes"]:
        facts = scene["facts"]["city_context"]
        if state := facts.get("game_state"):
            if [r["value"] for r in state["results"]] == [1, 0] and [
                [v["action"] for v in r["visibility"]] for r in state["results"]
            ] == [["hide", "show"], []]:
                lines.extend(["小游戏完成时切换邦布的显示状态，另一条分支未见这次切换。后续是否自动接话待核实。", ""])
        if change := next((a for a in facts["actions"] if a["action"] == "actor_exit"), None):
            gone, shown = change["hidden"]["name"], change["shown"]["name"]
            lines.extend([
                f"**{gone}离场，{shown}接话。** 旁白和两人的显示切换在同一节点。"
                f"任务表把这一步放在“{view.title(change['previous'])}”之后、“{view.title(change['following'])}”之前。", "",
            ])
            label = "考核结果 · 对白内部顺序已核实，入口待确认"
        elif actor := next((a for a in facts["actions"] if a["action"] == "shared_actor"), None):
            parent = view.index.steps[actor["peer"]]["parent_name"]
            lines.extend([f"《{parent}》也在这里与同一个人交谈。两条路线共用出场对象，无法确定哪一步发起这段对白。", ""])
            if actor["next"] and actor["peer_next"]:
                lines.extend([f"本线接着是“{view.title(actor['next'])}”，另一条路线接着是“{view.title(actor['peer_next'])}”。", ""])
            label = "两条路线共用的场景线索"
        elif clue := next((a for a in facts["actions"] if a["action"] == "rescue_cast"), None):
            if clue["relation"] == "position_and_name":
                lines.extend(["*治安官的出场名称键和站位与任务目标吻合，对象编号不同。以下只作场景对照。*", ""])
            elif clue["relation"] == "device_speaker":
                lines.extend(["Fairy 通过空洞深潜系统回应搜救请求。两次出发也用到这台设备，无法单靠它确定提示在哪一步响起。", ""])
            elif task["step"] == 10020254:
                lines.extend(["牧羊人介绍委托，两个回答都接回他催促尽快决定的叮嘱。发言槽位与登场槽位不同，五句台词的对象相同。", ""])
            if task["step"] == 10020255:
                lines.extend(["埃珐的站位指向本步，交谈内容与寻找铃有关。她的对白和阅读私信的先后尚未确认。", ""])
            label = "旧版主城交谈 · 触发方式待核实"
        else:
            label = "场景对照 · 任务发起方式待核实"
        lines.extend([f"<details><summary>{label}</summary>", ""])
        lines.extend(_dialogue(view, scene))
        lines.extend(["</details>", ""])
    for field, title in (("letters", "任务要求查看的私信"), ("available_letters", "可选私信"), ("invitations", "邀约私信")):
        for letter in task[field]:
            lines.extend([f"<details><summary>{title}</summary>", "", *letter_text(letter["routes"][side]), "</details>", ""])
    if visit := task.get("partner_visit"):
        lines.extend(meeting_text(view, task["step"], visit))
    if guide := task.get("tutorial"):
        lines.extend(tutorial_text(guide, side, escape))
    if guides := task.get("guide_gates"):
        lines.extend(available_guides(guides, side, escape))
    for level in task.get("level_routes", ()):
        lines.extend(level_text(view, level))
    for battle in task["battles"]:
        lines.extend(["**委托内的交谈**", ""])
        if len(battle["scenes"]) > 1:
            label = "按关卡中的前置关系排列。交互对白仍需玩家触发。" if battle["ordered"] else "部分交互没有固定先后。"
            lines.extend([f"*{label}*", ""])
        for scene in battle["scenes"]:
            cue = scene["facts"]["level"]
            note = trigger_text(cue["triggers"], False)
            if cue.get("macro", {}).get("requires_interaction"):
                note = "，".join(filter(None, (note, "与场景对象交互")))
            if note:
                lines.extend([f"*{note}*", ""])
            lines.extend(_dialogue(view, scene))
    return lines


def branch_page(records, tasks, labels, view):
    side = view.side
    name, other = ("铃", "M") if side == "F" else ("哲", "F")
    nav = f"[总目录](README.md) · [切换主角](season-branches-{other}.md) · [逐步依据](season-branches.jsonl)"
    by_chapter = defaultdict(list)
    for row in records:
        by_chapter[row["chapter"]].append(row)
    branches = {k for row in records for k in row["steps"]}

    def link(key):
        if key in branches:
            title = view.title(key).replace("[", "［").replace("]", "］")
            return f"[{title}](#objective-{key})"
        return _task_link(view, tasks, key)

    lines = [
        f"# 其他任务路线 · {name}视角", "", nav, "",
        "这里单列正文之外的任务，包括并列入口和旧版配置。组内按双向确认的任务关系阅读，组间可沿前后链接继续。", "",
        "任务条件只说明何时满足进度要求。对白的触发方式另列，检查点和其他任务对进度的读取只供核对。", "",
        "　·　".join(f"[{labels[ch]}](#branches-{ch})" for ch in by_chapter), "",
    ]
    for ch, groups in by_chapter.items():
        lines.extend([f'<a id="branches-{ch}"></a>', "", f"## {labels[ch]}", "",
                      f"[回到本章顺读]({ch}-route-{side}.md)", ""])
        for segment in groups:
            path = segment["steps"]
            first = path[0]
            battles = [view.title(t["step"]) for t in segment["tasks"] if t["battles"]]
            title = "、".join(battles) or view.title(first)
            if len(path) > 1 and not battles:
                title += " → " + view.title(path[-1])
            lines.extend([f'<a id="branch-{first}"></a>', "", f"### {title}", ""])
            if order := segment.get("outpost"):
                label = "罗兰的区域巡防邀约" if order["visit"] == "patrol" else "蕾的私信、苍角报到与罗兰的作战桌"
                lines.extend([f"<details><summary>{label}</summary>", "", *outpost_text(view, order), "</details>", ""])
                if alt := segment.get("outpost_alternative"):
                    lines.extend(["<details><summary>另一种开场 · 录像店来电</summary>", "",
                                  *outpost_text(view, alt, intro_only=True), "</details>", ""])
            promotion = segment.get("promotion_order")
            if promotion:
                lines.extend(["**第一次声望晋升 · 绳之道Ⅰ**", "",
                              "*以下按任务目标和对白内容对照，具体触发时机待核实。考核前和领取奖励后的两组选项各有共同答复。*", ""])
            if segment["cycle"]:
                lines.extend(["*环形配置，起点未定。*", ""])
            if repeated := segment.get("repeated_goals"):
                lines.extend(["**重复目标**　以下任务文字和对象相同，暂时无法确认是否需要重复操作。", ""])
                for pair in repeated:
                    a, b = pair["steps"]
                    refs = "、".join(f"[第 {path.index(k) + 1} 步](#objective-{k})" for k in (a, b))
                    note = "描述不同" if not pair["same_description"] else "描述相同"
                    check = "完成条件相同" if pair["same_completion"] else "完成条件有所不同"
                    lines.append(f"- {view.title(a)}　{refs}。{note}，{check}。")
                lines.append("")
            if rescue := segment.get("rescue"):
                between = " → ".join(link(k) for k in rescue["between"])
                lines.extend([
                    f"**两次搜救之间**　{between}", "",
                    "第一场委托完成后，任务目标依次转向四次询问。第二场委托由“回家开始新的搜救行动”检查，"
                    "后面的“在旧工地空洞区域搜救”没有同样的完成条件。", "",
                    "*这条旧版路线保留了哲寻找铃的共用原文。主城场景只供对照，关卡内的调用另有节点依据。*", "",
                ])
                if alt := segment.get("rescue_comparison"):
                    lines.extend([
                        f"《{_name(view, alt['parent'])}》也列出了这两项委托。该路线检查状态 2，"
                        "第一章幕间检查状态 3。两条路线的临街出口到回家之间，只有幕间直接连着查看私信的步骤。", "",
                    ])
            if before := segment["previous"]:
                label = "前置任务" if len(before) == 1 else "汇入本组的路径，是否都要完成待核实"
                lines.extend([label + "　" + " · ".join(map(link, before)), ""])
            for i, task in enumerate(segment["tasks"], 1):
                key = task["step"]
                sibling = sibling_targets(view.index, task["objects"]).get(side)
                targets = [sibling] if sibling else task["objects"]
                names = list(dict.fromkeys(o["name"] for o in targets if o.get("name")))
                note = "　*" + "、".join(names) + "*" if names and len(names) <= 3 else ""
                link_text = _task_link(view, tasks, key)
                heading = f"**{i}. {link_text}**" if len(path) > 1 else link_text.replace(f"[{view.title(key)}]", "[任务原文]")
                lines.extend([f'<a id="objective-{key}"></a>', "", heading + note, ""])
                history = task.get("history", {})
                if refs := history.get("comparisons"):
                    inline = any(ref["category"] in ("dialogue_comparison", "parallel_comparison", "rescue_replay",
                                                     "older_comparison", "agent_replay")
                                 for ref in refs)
                    label = "展开旧版对白与选择对照" if inline else "核对旧版任务与演出"
                    lines.extend([f"[{label}]({history['links'][side]})", ""])
                    if any(r["category"] == "meeting_actor" for r in refs):
                        lines.extend([f"[对照临街出口的两段交谈](season-history-{side}.md#street-meeting)", ""])
                lines.extend(_body(view, task))
                if promotion and not task["context_scenes"]:
                    lines.extend(promotion_dialogue(view, promotion, step=key))
                lines.extend(_audit(view, tasks, task, link))
            if after := segment["next"]:
                label = "后续任务" if len(after) == 1 else "后续分支"
                lines.extend([label + "　" + " · ".join(map(link, after)), ""])
    return "\n".join([*lines, nav, ""])
