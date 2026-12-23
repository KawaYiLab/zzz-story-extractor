"""Read one independent assignment without merging it into the chapter timeline."""

from __future__ import annotations

from ..clean import catalog_text
from .branch_detours import (
    detour_path,
    detour_progress,
    menu_location,
    object_evidence,
    related_entries,
)
from .branch_outpost import desk_step, phone_step
from .branch_view import _description, level_text
from .city_letters import _literal
from .partner_visit_view import meeting_text
from .tutorials import tutorial_text
from .visit_chats import MEETING_LOG


def entry_notes(view, key):
    entries = list(related_entries(view.index, view.quests, key))
    if not entries:
        return []
    rows = ["## 关联的独立委托", "", "以下入口会检查这项进度，实际开始时间还取决于其他条件和玩家操作。", ""]
    for parent, root, checks in entries:
        summary, _, _ = _conditions(view, checks)
        name = view.quests[parent]["name"]
        rows.append(f"- **《{name}》**　{summary}")
        if view.detail:
            expr = view.index.steps[root]["activation"]["expression"]
            rows.append(f"  - 父任务 `{parent}`，首步 `{root}`，条件 `{expr}`。")
    return [*rows, ""]


def _conditions(view, checks):
    """Describe the same prerequisites when entering via a parent or a checked objective."""
    opening, prior, details = [], [], []
    promotion = None
    for check in checks:
        if check["kind"] == 3007:
            opening.append(f"绳网等级达到 {check['level']} 级" if check["level"] else "绳网等级要求待核实")
            details.append(f"等级条件 `{check['id']}`")
            continue
        key, state = check["step"], check["state"]
        title = view.title(key)
        details.append(f"`{check['id']}`（`{check['kind']}` 检查 `{key}` 状态 {state}）")
        if check["kind"] == 3540:
            prior.append(f"另查旧目标“{title}”的进度，具体状态含义待核实")
        elif check.get("level_check"):
            prior.append(f"旧目标“{title}”须已完成")
            details.append(f"旧目标自身的完成条件 `{check['level_check']}` 只检查绳网等级 1 级")
        elif (trial := check.get("promotion")) and view.quests.get(trial["quest"], {}).get("kind") == 3:
            promotion = trial
            opening.append(f"完成晋升试炼《{view.quests[trial['quest']]['name']}》")
            details.append(f"晋升目标用 `{trial['id']}` 检查 `{trial['quest']}` 状态 3")
        else:
            opening.append(f"完成目标“{title}”")
    return "。".join(opening + prior or ["完整条件待核实"]) + "。", details, promotion


def _entrance(view, path, progress, access):
    checks = progress["entrance"]
    levels = [c for c in checks if c["kind"] == 3007]
    summary, details, promotion = _conditions(view, checks)
    result = ["**开启条件**　" + summary, ""]
    if view.detail and details:
        step = view.index.steps[path[0]]
        result.extend([f"父任务 `{step['parent']}`，首步开启条件 `{step['activation']['expression']}`。"
                       + "、".join(details) + "。", ""])
    if path[0] == 225030101 and any(c.get("step") == 10021180 for c in checks):
        result.extend(["*旧目标和这条委托都提到修理邦布。仅凭入口检查，无法认定要修两次。*", ""])
    client = progress.get("client", {})
    if feature := client.get("feature"):
        for note in _feature_notes(feature, view.detail, access):
            result.extend([note, ""])
    menus = [menu_location(view.index, access)] if access is not None else client.get("menus", ())
    tips = dict.fromkeys(_literal(catalog_text(t["text"])) for m in menus
                         for t in (m.get("locked", {}), m) if t.get("text"))
    if tips:
        result.extend(["**相关入口提示**", "", *(f"- {tip}" for tip in tips), ""])
    portals = {m["portal"]["teleport"] for m in menus if "portal" in m}
    if portals:
        rows = [r for r in client["interfaces"] if r["source"] == "TeleportConfig" and r["reader"] in portals]
        if (len(rows) == len(portals) and all(r["section"] == 151 and r["area"] == 100001 for r in rows)):
            positions = {r["position"] for r in rows}
            pairs = [{t["quest"] for t in m["portal"]["rule"]["terms"]} for m in menus if "portal" in m]
            if (positions == {"Zero_PlayerPos_HadalEnter"} and path[0] == 225050101
                    and all(pair == {10021139, 225050104} for pair in pairs)):
                result.extend(["同一菜单还列有前往作战桌的选项。首次和罗兰交谈后就满足该选项的进度条件。", ""])
            if (positions == {"Zero_PlayerPos_AbyssEnter"} and path[0] == 225040101
                    and all(pair == {10021200, 225040106} for pair in pairs)):
                result.extend(["同一菜单还列有前往零号空洞作战电脑的选项。完成连接 HDD 的目标后就满足该选项的进度条件。", ""])
    if view.detail:
        if promotion and len(levels) == 1:
            level = levels[0]
            terms = [promotion, dict(id=level["id"], kind=3007, arguments="")]
            if any(m["rule"]["terms"] == terms and m["rule"]["logic"] == "all" for m in menus):
                result.extend(["有的菜单直接检查晋升委托和等级。跳转目标是父任务，首步另查主城进度。", ""])
        for menu in menus:
            gate = menu["rule"]["expression"]
            note = f"菜单条件 `{gate}`，" if gate else ""
            owners = [str(k) for k, _ in menu.get("menus", ()) if access is None or k == access]
            prefix = f"`AccessConfig {'、'.join(owners)}` → " if owners else ""
            result.extend([prefix + f"`{menu['source']} {menu['reader']}` → `QuestAccessConfig {menu['access']}` → "
                           f"父任务 `{menu['parent']}`。{note}提示 `{menu['tip']}`。", ""])
            if portal := menu.get("portal"):
                result.extend([f"同组另有传送选项 `{portal['reader']}`，检查 `{portal['rule']['expression']}`，"
                               f"指向传送点 `{portal['teleport']}`。锁定提示来自 `{menu['locked']['reader']}`。", ""])
    return result


def _feature_notes(feature, detail, access):
    """A returning player's shortcut checks a feature, never an assignment's first line."""
    tips = {t["source_key"]: t for t in feature["tips"]}
    if "UnlockTips_FG_Abyss" in tips:
        yield "**玩法解锁**　" + _literal(catalog_text(tips["UnlockTips_FG_Abyss"]["text"])) + "。"
    if access is not None:
        return
    for hint in dict.fromkeys(r["text"] for r in feature["returning"] if "或" in r["text"]):
        yield "**回归任务提示**　" + _literal(catalog_text(hint)) + "。"
    if not detail:
        return
    if node := feature.get("journey"):
        yield (f"旅程节点 `{node['id']}`「{node['name']}」检查 `{node['rule']['expression']}`，"
               f"其中功能编号为 `{feature['id']}`。该节点未列出跳转委托。")
    for key, hint in tips.items():
        ids = "、".join(str(t["id"]) for t in feature["tips"] if t["source_key"] == key)
        yield f"`UnlockConfig {ids}`　{_literal(catalog_text(hint['text']))}"
    for item in feature["returning"]:
        target = "传送点" if item["kind"] == 2 else "界面目标"
        yield (f"`BackflowTask {item['id']}` 读取 `{item['rule']['expression']}`（功能 `{feature['id']}`），"
               f"经 `AccessConfig {item['access']}` 指向{target} `{item['target']}`。"
               f"提示原文　{_literal(catalog_text(item['text']))}")


def _progress(view, key, progress):
    info = progress["checks"].get(key, {})
    access = [r for r in progress["access"] if r["step"] == key]
    readers = {(r["source"], r["reader"]) for r in access}
    if info.get("kind") == "mission":
        name = view.quests[info["quest"]]["name"]
        if info["rule"]["logic"] == "any":
            yield f"完成《{name}》是满足这一步的途径之一。"
        else:
            yield f"本步检查《{name}》是否完成。"
    entry = next((m for m in progress.get("mission_entries", ()) if m["step"] == key), None)
    if entry:
        name = view.quests[entry["mission"]]["name"]
        yield (f"完成上一步或第一章幕间的同名目标，均可满足《{name}》的开放条件。"
               + ("这里还要求完成这项委托。" if info.get("kind") == "quest" else ""))
        if view.detail:
            yield (f"`{entry['mission']}` 读取 `{entry['rule']['expression']}`，"
                   f"允许 `{entry['before']}` 或 `{entry['peer']}` 完成。")
    elif info.get("kind") == "quest":
        name = view.quests[info["quest"]]["name"]
        yield f"上一步完成后满足《{name}》的开放条件。本步检查这项委托是否完成。"
    if key == 225040108 and progress.get("replays"):
        titles = "、".join(f"《{view.index.episodes[e]['name']}》" for e in progress["replays"])
        yield f"与六课交谈后，{titles}满足回放解锁条件。现场播放时机待核实。"
    if ("mission", 122811201) in readers and not any(m["before"] == key for m in progress.get("mission_entries", ())):
        yield f"询问结果后，满足《{view.quests[122811201]['name']}》的开放条件。"
    if info.get("kind") == "tutorial" and info["group"] == 202:
        yield "这里要求完成作战电脑的引导，未要求打通「战线肃清」。"
    if ("object", 104201) in readers:
        rules = [r["rule"] for r in access if (r["source"], r["reader"]) == ("object", 104201)]
        shared = any(
            r["source"] == "TeleportConfig" and r["reader"] == 100 and r["position"] == "Street_Teleport_ToMewji"
            and r["rule"] in rules for r in progress.get("client", {}).get("interfaces", ())
        )
        targets = "常规交谈和六分街传送点" if shared else "常规交谈"
        yield f"与喵吉长官交谈后，就满足了{targets}的进度条件。接下来的职责介绍另查引导进度。"
    if ("object", 102101) in readers:
        yield "问完情况后，满足作战电脑的交互条件。"
    if ("object", 102202) in readers:
        yield "蕾的常规交谈也检查这一步的完成进度。下一步仍找她，话题转到物资。"
    if ("object", 102201) in readers and progress["checks"].get(225050105, {}).get("kind") == "desk":
        yield "首次与罗兰交谈后，满足作战桌的入口条件。查看详情另有完成条件。"
    for title in dict.fromkeys(r["title"]["text"] for r in access if r["source"] == "PopupWindowConfig"):
        yield f"完成这一步后，满足「{title}」的提示条件。"
    if (key == 225070104 and not view.index.steps[key]["completion"]["expression"]
            and progress["checks"].get(225070103, {}).get("kind") == "visit"
            and view.quests[key]["target"] == view.quests[225070103]["target"]):
        yield (f"这一步与上一步同名，没有再次检查会面进度。[公开录像]({MEETING_LOG})里只有一次会面，"
               "看完「代理人邀约」的说明后，委托就从任务页消失。")
    if client := progress.get("client"):
        if key == 225060102:
            child = next(c for c in client["children"] if c["step"] == key)
            refs = child.get("mission_refs")
            following = next(c for c in client["children"] if c["step"] == 225060103)
            if (refs == [[19, 12240101], [20, 12240111]]
                    and [r["id"] for r in following["listed"]] == [12240101]
                    and progress["checks"].get(225060103, {}).get("quest") == 12240101
                    and progress["checks"][225060103]["rule"]["expression"] == "1191750001|1140140040"
                    and all(view.quests.get(k, {}).get("kind") == 3 and view.quests[k].get("name") for _, k in refs)):
                first, second = (view.quests[k]["name"] for _, k in refs)
                yield (f"这段交谈关联《{first}》和《{second}》。"
                       f"下一步只明确列出《{first}》，尚未确认完成《{second}》能否推进剧情。")
            if view.detail and (diff := progress.get("rally_targets")):
                former = "、".join(f"`{tag}`" for tag in diff["former_targets"])
                yield (f"同名旧目标 `{diff['former']}` 指向 {former}，没有直接后继。"
                       f"这条独立委托沿用上一步的对象 `{diff['targets'][0]}`，随后转到空洞深潜系统。")
        if feature := client.get("feature"):
            tips = {t["source_key"] for t in feature["tips"]}
            if (key == 225040107 and info.get("quest") == 122811101 and "journey" in feature
                    and {"AbyssText_S2_UnlockTips", "LockTip_ZeroHollow"} <= tips):
                yield ("旅程中「零号空洞」对应的功能提示写的是完成《资质考核》时解锁。"
                       "另一处提示要求完成整条《「零」异事件》，两处说明的范围不同。")
            if key == 225040109 and "AbyssText_101002_Function_Unlock_001" in tips:
                yield "有几项功能的提示都写着向蕾了解考核结果后解锁。"
            if key == 225040110 and "AbyssText_Collect_UnlockTips" in tips:
                yield "相关功能提示提到蕾对「战线肃清」的介绍，介绍与电脑引导之间的先后待核实。"
            if key == 225040113 and "AbyssText_Shop_UnlockTips" in tips:
                yield "商店提示写明，听完卡斯珀介绍如何申领物资后解锁。"
        interfaces = client["interfaces"]
        for r in interfaces:
            if r["source"] == "TeleportConfig" and r["rule"]["logic"] in ("any", "single") and any(
                t.get("quest") == key and t.get("state") == 3 for t in r["rule"]["terms"]
            ):
                if r["reader"] == 1038 and r["page"] == "UIShoppingMallCasperPageController":
                    yield "开通购买权限后，就满足了前往卡斯珀商店的传送条件。"
                if r["reader"] == 1059 and r["page"] == "UIAbyssS2EntrancePageController":
                    yield "汇报后，前往零号空洞的另一处传送入口也满足了进度条件。"
                if view.detail:
                    yield f"传送点 `{r['reader']}` · `{r['position']}`　检查 `{r['rule']['expression']}`。"
            if r["source"] == "PopupWindowConfig" and r["reader"] == 999140501 and info.get("kind") == "desk":
                if r["other"] == r["rule"]["expression"] == "30120042":
                    yield "式舆防卫战的说明弹窗和作战桌共用这项检查，打开弹窗的具体时机待核实。"
            if key == 225070104 and r["source"] == "PopupWindowConfig" and r["reader"] == 999140201:
                if r["rule"]["logic"] == "any" and any(t.get("quest") == key and t.get("state") == 3
                                                       for t in r["rule"]["terms"]):
                    yield "完成这一步后，满足「代理人邀约」的说明弹窗条件。"
        if view.detail:
            for item in client["children"]:
                if item["step"] != key:
                    continue
                for obj in item["objects"]:
                    yield f"目标 `{obj['tag']}`　{obj['name']} · `{obj['position']}`。"
                for slot, mission in item.get("mission_refs", ()):
                    yield f"主城任务字段 `{slot}` 引用 `{mission}`。"
                for listed in item["listed"]:
                    yield f"登记委托 `{listed['id']}`，类型 `{listed['kind']}`，子类 `{listed['subtype']}`。"
                    if matches := listed.get("matching"):
                        yield (f"另一项条件的类型和子类与这项委托相符。当前表共有 {len(matches)} 项符合这个分类，"
                               "尚未核实它们能否互相替代。")
    if ("NewbieGroup", 69) in readers:
        yield "这一步完成后，满足邀约引导的开启条件。"
    if key == 225040115 and (end := progress.get("assessment")):
        greeting = view.title(end["after_main"])
        yield f"本委托到告别结束。第一章幕间的另一条路线在告别后还有“{greeting}”。"
        if end["alternatives"]:
            yield f"另有 {len(end['alternatives'])} 处开启条件接受任一进度，完成本委托或完成幕间的“{greeting}”即可。"
        if view.detail:
            for label, entries in (("任选条件", end["alternatives"]), ("混合条件，保留原式", end["mixed"])):
                for expr in dict.fromkeys(r["expression"] for r in entries):
                    ids = "、".join(str(r["reader"]) for r in entries if r["expression"] == expr)
                    yield f"{label}　`{ids}` 读取 `{expr}`。"
    if view.detail:
        for r in access:
            if r["source"] == "object":
                yield (f"下一步 `{r['following']}` 的目标对象 `{r['reader']}` 读取 `{r['rule']['expression']}`。"
                       "满足其中一项即可通过这项检查。")
                continue
            yield f"`{r['source']} {r['reader']}` 读取 `{r['rule']['expression']}`。"


def _scenes(view, key, dialogue, *, search):
    if order := dialogue.get("outpost"):
        if search and key == 225050103:
            return ["*从找蕾到返回罗兰处，相关对白见「式舆防卫战 · 罗兰与作战桌」。*", ""]
        return phone_step(view, order, key) or ([] if search or key == 225050105 else desk_step(view, order, key))
    scenes = [r for r in dialogue.get("comparisons", ()) if r["step"] == key]
    lines = []
    if shared := dialogue.get("shared"):
        lines.extend(_shared_text(view, key, shared, search))
    if len(scenes) > 1:
        lines.extend(["*以下是同一站位的两种开场。选用条件和先后未确定，分开阅读。*", ""])
    if any(r["scope"] == "position_and_actor" for r in scenes):
        lines.extend(["*伊埃斯先开口，切换到录像店内的任务站位后，家人接话。*", ""])
    if key == 225060101 and scenes:
        lines.extend(["*任务写的是「唱片箱」，两段对白都说「信箱」。原文用词有出入。*", ""])
    if key == 225060102 and scenes:
        lines.extend(["*两种回答在打开地址前汇合。随后家人先说起委托页面，再提到中间商。*", ""])
    for scene in scenes:
        label = scene["title"]
        if view.detail:
            label += f"　`{scene['media']}`"
            facts = scene["routes"][view.side]
            if "position" in facts:
                label += f" · `{facts['position']}` · 显示对象 `{facts['show']}`"
        if len(scenes) > 1:
            label = "开场对照 · " + label
        if scene["scope"] == "shared_objective":
            label = "幕间对白对照 · " + label
            if view.detail:
                label += f" · 同目标 `{scene['peer']}`"
        lines.extend(view.dialogue(scene["media"], label=label))
    return lines


def detour_text(view, path, progress, dialogue, *, search=False, only=None, hollow=None, access=None):
    """Use the same objective boundaries for the command line, the reading and the search corpus."""
    out = _entrance(view, path, progress, access) if only in (None, path[0]) else []
    if view.lines is not None:
        note = ("目标按任务前后关系排列。对白按内容对照，具体触发时机待核实。"
                if dialogue else "尚未核实两个视角的开场对白，以下保留任务目标。")
        out.extend([f"*{note}*", ""])
    visit = progress["checks"].get(225070103, {})
    objects = {r["tag"]: r for r in object_evidence(view.index, path, progress.get("client", {}))} if view.detail else {}
    for number, key in enumerate(path, 1):
        if only is not None and key != only:
            continue
        step = view.index.steps[key]
        out.extend([f"### {number:02d} · {view.resume_label(key)}", ""])
        if view.context and view.quests[key]["description"]:
            out.extend([_description(view, key), ""])
        if view.detail:
            if step["city_targets"] and "client" not in progress:
                out.extend(["任务目标对象　" + "、".join(f"`{tag}`" for tag in step["city_targets"]), ""])
            for tag in step["city_targets"]:
                for field, label in (("interactions", "对象交互"), ("defaults", "默认交互")):
                    for action in objects[tag].get(field, ()):
                        out.extend([f"{label}　`{tag}` → `{action['id']}`，配置标签“{action['name']}”。", ""])
            if rule := step["completion"]["expression"]:
                out.extend([f"完成条件　`{rule}`", ""])
        client = progress.get("client", {})
        if key == 225070101 and any(
            r["source"] == "DirectoryConfig" and r["contact"] == 10001 and r["rule"]["logic"] == "any"
            and any(t.get("quest") == key and t.get("state") == 1 for t in r["rule"]["terms"])
            for r in client.get("interfaces", ())
        ):
            out.extend(["这一步开始时，就能满足安比的通讯录条件。", ""])
        out.extend(_scenes(view, key, dialogue, search=search))
        for note in _progress(view, key, progress):
            out.extend([note, ""])
        if key == 225020102 and (cargo := client.get("cargo")):
            out.extend(cargo_text(view, cargo, hollow))
        if view.context and (item := client.get("item")) and item["description"]:
            if (key, item["id"]) in ((225030106, 4000001), (225060101, 4000009)):
                out.extend([f"**物品说明 · {item['name']}**　{_literal(catalog_text(item['description']))}", ""])
        if key == 225060102 and view.lines is not None:
            out.extend(_fairy_text(view, progress))
        if key == 225050105 and view.detail and dialogue.get("outpost"):
            out.extend(["该步和旧路线都检查 `30120042`（`ID:43`），写入时机待核实。", ""])
        if progress["checks"].get(key, {}).get("kind") == "tutorial":
            out.extend(tutorial_text(step["city_tutorial"], view.side, _literal, detail=view.detail,
                                     show_lines=view.lines is not None))
        if visit.get("kind") == "visit":
            if key == visit["previous"]:
                out.extend(view.task_letter(key, step["partner_invite"], shared=True))
            if key == visit["step"]:
                out.extend(meeting_text(view, key, step["partner_visit"], shared=True))
        if view.detail:
            for level in progress.get("levels", ()):
                if level["step"] == key:
                    out.extend(level_text(view, level))
    return out


def detour_notes(view, key):
    """Keep existing battle, outpost and invitation views intact on a focused lookup."""
    path = detour_path(view.index, view.quests, view.index.steps[key].get("parent"))
    if key not in path:
        return []
    progress = detour_progress(view.index, view.quests, path)
    out = detour_context(view, key)
    if key == path[0]:
        out.extend(_entrance(view, path, progress, None))
    for note in _progress(view, key, progress):
        out.extend([note, ""])
    if view.detail:
        for level in progress.get("levels", ()):
            if level["step"] == key:
                out.extend(level_text(view, level))
    return out


def detour_context(view, key):
    parent = view.index.steps[key].get("parent")
    path = detour_path(view.index, view.quests, parent)
    if key not in path:
        return []
    pos = path.index(key)
    names = [f"**{view.title(k)}**" if k == key else view.title(k) for k in path[max(0, pos-1):pos+2]]
    label = f"第 {pos+1} 步，共 {len(path)} 步"
    if view.detail:
        label += f" · 父任务 `{parent}`"
    return [f"> 《{view.quests[parent]['name']}》 · {label}　" + " → ".join(names), ""]


def _shared_text(view, key, shared, search):
    def show(token, label):
        return view.dialogue(token, label=label + (f"　`{token}`" if view.detail else ""))

    if shared["kind"] == "shepherd" and key == 225040102:
        return ["*两条任务路线共用牧羊人的站位。下面的登门交谈可以对照，具体入口待核实。*", "",
                *show(shared["media"][0], "牧羊人深夜登门")]
    if shared["kind"] != "repair":
        return []
    request, repair, thanks, note = shared["media"]
    if key == 225030102:
        return ["*门外的喵吉、故障邦布和修好后的喵吉都与第一章幕间的任务目标相符。*", "",
                *([] if search else show(request, "喵吉长官请人寻找故障邦布"))]
    if key == 225030103:
        lines = [] if search else show(repair, "尝试修理邦布")
        lines.extend(["*两个回答都进入同一场修理小游戏。完成和未完成各有一个结果，没有指定下一段交谈。*", ""])
        if view.detail:
            facts = shared["routes"][view.side]
            lines.extend([f"脚本节点 `{facts['at']}` 对目标 `{facts['npc']}` 开启小游戏 `{facts['game']}`。"
                          "两条结束路径分别写入 `GameCompleted` 的 1 和 0。", ""])
        return lines
    if key == 225030104 and not search:
        return show(thanks, "喵吉长官得知邦布已经修好")
    if key == 225030106:
        lines = ["*喵吉提到市民奖章，交谈末尾展示六分街的笔记。笔记与职责引导之间的先后仍待核实。*", ""]
        return lines if search else lines + show(note, "市民奖章和六分街的笔记")
    return []


def _fairy_text(view, progress):
    hints = [r for r in progress.get("client", {}).get("interfaces", ())
             if r["source"] == "HollowFairyConfig" and r["group"] == 10020]
    hints.sort(key=lambda r: r["position"])
    if [r["position"] for r in hints] != [1, 2, 3] or not all(
        r["text"] and r["rule"]["logic"] == "single" and r["rule"]["terms"][0].get("quest") == 225060102
        and r["rule"]["terms"][0].get("state") == 3 for r in hints
    ):
        return []
    lines = ["**Fairy 的拉力委托提示**", "", "*和家人谈完后便满足提示条件，显示时机待核实。*", ""]
    for r in hints:
        prefix = f"`{r['reader']}`　" if view.detail else ""
        lines.extend(["> " + prefix + _literal(catalog_text(r["text"])), ""])
    return lines


def cargo_text(view, cargo, focus=None):
    first, last = cargo["steps"]
    item = cargo["item"]
    lines = []
    if view.context and view.quests[cargo["mission"]]["description"]:
        lines.extend([_description(view, cargo["mission"]), ""])
    goals = [f"**{view.title(k)}**" if focus == k else view.title(k) for k in (first["step"], last["step"])]
    lines.extend(["**空洞内的目标**　" + " → ".join(goals), ""])
    if view.context or view.lines is not None:
        lines.extend([f"**物品说明 · {item['name']}**　{_literal(catalog_text(item['description']))}", ""])
    if view.lines is not None:
        lines.extend(["*货箱有两种状态，未确认会依次出现。*", ""])
        for event, start in zip(first["events"], (2, 0), strict=True):
            prefix = f"AutoEvent{event['event']}_"
            title, body = (event["texts"][prefix + str(n)] for n in (start, start + 1))
            lines.extend([f"**{title}**　{_literal(catalog_text(body))}", ""])
    if view.detail:
        full, empty = first["events"]
        end, = last["events"]
        lines.extend([
            f"委托 `{cargo['mission']}` 的起点为 `{first['step']}`，后继为 `{last['step']}`。"
            f"货箱事件 `{full['event']}` 关联一次性奖励 `{cargo['reward']}` 的物品 `{item['id']}`。"
            f"空箱事件 `{empty['event']}` 没有对应奖励。两个事件均有 `PassiveTrigger` 标记，"
            "尚未查到由哪一步操作触发。", "",
            f"离开目标检查普通事件 `{end['event']}`。地图 `{cargo['map']}` 登记的战斗事件 "
            f"`{cargo['battle_event']}` 与该事件共用 `BattleID:{cargo['battle']}`。未确认实际战斗次数。", "",
        ])
    return lines
