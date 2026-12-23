"""Scott Outpost. Compare the two arrivals without playing both, or joining the later patrol."""

from __future__ import annotations

from .branch_progress import _single, _state, _terms
from .city_cast import _speaker
from .city_goals import linear_objectives, matches_objective
from .city_letters import letter_text
from .city_route import require, required_stages, verify_scene
from .dialogue_graph import control_graph, reunions
from .legacy_letters import outpost_letter
from .older_catalog import catalog_chapter
from .voice import reading

DEFENSE = (10021137, 10021138, 10021146, 10021139, 10021140, 10021141, 10021142)
INDEPENDENT = tuple(range(225050101, 225050108))
PATROL = (10021189, 10020191, 10020185, 10020186)
_ARRIVE = ("perform:30200008", "perform:3020093")
_PHONE = ("perform:30100310", "perform:30100311")
DESK = ("perform:3020083", "perform:3020084", "perform:3020094", "perform:3020088")
_PATROL = ("perform:30100188", "perform:30100189", "perform:30100190")


def outpost_sources(index, quest=None, token=None):
    if quest in DEFENSE or token in _ARRIVE:
        tokens = _ARRIVE + DESK
    elif quest in INDEPENDENT or token in _PHONE:
        tokens = _PHONE + DESK
    elif quest in PATROL or quest == 10020190 or token in _PATROL:
        tokens = _PATROL
    elif token in DESK:
        tokens = DESK
    else:
        return ()
    if index.diagnostics.get("season_one", {}).get("status") != "checked":
        return ()
    for t in tokens:
        item = index.media.get(t, {})
        if (item.get("id") != t or item.get("kind") != "Chat" or item.get("status") != "linked"
                or not item.get("registry_only") or item.get("binding") != "perform_asset"
                or set(item.get("assets", {})) != {"F", "M"}
                or not set(item["assets"].values()) <= item.get("dialogue", {}).keys()):
            return ()
        if item.get("scenes"):
            if [s["chapter"] for s in item["scenes"]] != ["Chapter01" if t in _PHONE + _PATROL else "Chapter02"]:
                return ()
        elif catalog_chapter(item) != "Chapter02":
            return ()
    return tokens


def roland_endings(item, routes):
    """Two distinct last lines. Exactly one is reached before the common silent exit."""
    endings = {}
    for side in ("F", "M"):
        proof = item["dialogue"][item["assets"][side]]
        lines = reading(item, routes[side], side)
        copies = [line for line in lines if line.get("speaker") == "罗兰" and "可靠的外援" in line["text"]]
        require(len(lines) == 38 and len(copies) == 2 and copies[0]["text"] == copies[1]["text"]
                and lines[13].get("speaker") == "罗兰" and "式舆防卫战" in lines[13]["text"]
                and lines[20].get("speaker") == "罗兰" and "疑问" in lines[20]["text"],
                "罗兰的追问和外援对白不符")
        positions = [r["_address"] for r in copies]
        keys = [proof["sections"][s][i]["say"] for s, i in positions]
        require(keys == [["Chat_Chapter02_84_38"], ["Chat_Chapter02_84_34"]], "罗兰两条分支末句原文键变化")
        nodes, edges = control_graph(proof["sections"], side)
        joins = reunions(nodes, edges)[0]
        require(joins.get((1, 3)) == (2, 0) and joins.get((6, 1)) == (7, 4)
                and joins.get((5, 2)) == (8, 2) and nodes[8, 2] == {"say": []} and not edges[8, 2],
                "罗兰的选择汇合点不符")
        required_stages(proof, side, [[(1, 3)], [(2, 0)], [(3, 1)], [(5, 1)], [(5, 2)], positions, [(8, 2)]])
        endings[side] = [dict(at=list(at), key=key[0], line=row["line_id"])
                         for at, key, row in zip(positions, keys, copies, strict=True)]
    return endings


def _track(index, quests, keys, parent):
    return (all(k in index.steps and index.steps[k].get("parent") == parent
                and not index.steps[k].get("city_events") and matches_objective(index, quests, k, legacy=True)
                for k in keys) and linear_objectives(index, keys) == list(keys))


def _desk(index, quests):
    steps = index.steps
    if not (_track(index, quests, DEFENSE, 100302000) and _track(index, quests, INDEPENDENT, 2250501)):
        return None
    for a, b, tag, name in zip(DEFENSE[1:6], INDEPENDENT[1:6], (201069, 201087, 102302, 102201, 102302),
                               ("苍角", "蕾", "罗兰", "式舆防卫战", "罗兰"), strict=True):
        objects = steps[a].get("city_objective", {}).get("objects", ())
        if (steps[a]["city_targets"] != [tag] or steps[b]["city_targets"] != [tag]
                or [(obj["tag"], obj.get("name")) for obj in objects] != [(tag, name)]
                or steps[a]["completion"] != steps[b]["completion"]
                or a in DEFENSE[3:6] and any(quests[a][k] != quests[b][k] for k in ("target", "description"))):
            return None
    check = _single(steps[10021140])
    if (check != dict(id=30120042, kind=3012, arguments="ID:43")
            or "作战桌" not in quests[10021140]["target"] or "再确认" not in quests[10021141]["description"]
            or "发私信" not in quests[10021146]["description"] or "打电话" not in quests[225050103]["description"]):
        return None
    result = dict(steps=list(DEFENSE[3:6]), peers=list(INDEPENDENT[3:6]), check=check)
    # A teleport or a default object can already read the FIRST talk.
    # Neither writes ID:43, nor does the text of the shared newsstand interaction.
    access = index.diagnostics.get("season_access", {})
    for gate in access.get("gates", ()):
        if (gate["source"] == "TeleportConfig" and gate["reader"] == 1014
                and gate.get("position") == "Zero_PlayerPos_HadalEnter" and _opens(gate["rule"])):
            result["teleport"] = gate["reader"]
    for obj in index.diagnostics.get("season_conditions", {}).get("defaults", ()):
        if obj["tag"] == 102201 and any(c["slots"] == [1] and _opens(c["rule"]) for c in obj["checks"]):
            result["object"] = obj["tag"]
    for t in index.diagnostics.get("city_objectives", {}).get("transitions", ()):
        note = t.get("loading", {})
        if (t["id"] == 10232 and t["enabled"] and t.get("named_step") == 10021139
                and t["position"] == "Zero_PlayerPos_Chapter002_10021139_1"
                and note.get("tip") == 10021139 and note["source_key"] == "Chat_Chapter02_84_39"
                and "打断了罗兰的话" in note["text"] and "对空六课苍角，前来报到" in note["text"]):
            result["arrival"] = dict(transition=t["id"], **note, caller_verified=False)
    return result


def _phone(index, routes):
    entry = index.steps[INDEPENDENT[0]]
    terms = _terms(entry["activation"])
    if (entry["city_targets"] != [201116] or entry["activation"]["logic"] != "all" or len(terms) != 3
            or _state(terms[0]) != dict(step=10021137, state=4, kind=3540, id=1045400002)
            or _state(terms[1]) != dict(step=10020243, state=3, kind=3014, id=1040141006)
            or terms[2] != dict(id=30070035, kind=3007, arguments="")):
        return None
    item = index.media[_PHONE[0]]
    conflict = {}
    for side, lead, speaker in (("F", "铃", "伊埃斯"), ("M", "哲", "哲")):
        lines = reading(item, routes[side], side)
        if len(lines) != 12:
            return None
        first = lines[0]
        s, n = first["_address"]
        origin = _speaker(item, routes[side], side, n, section=s, allow_zero=True)
        if (not origin or origin["name"] != speaker or lead + "，你回来了" not in first["text"]
                or lines[8].get("speaker") != "伊埃斯"):
            return None
        if speaker == lead:
            conflict[side] = dict(line=first["line_id"], at=[s, n], **origin)
    return dict(activation=entry["activation"], speaker_conflict=conflict)


def _opens(rule):
    terms = _terms(rule)
    return rule.get("logic") == "any" and len(terms) == 2 and {
        (s["step"], s["state"]) for t in terms if (s := _state(t)) and s["kind"] == 3014
    } == {(10021139, 3), (225050104, 3)}


_PICKS = {
    _ARRIVE[0]: [(0, None, "零号空洞"), (1, None, "找蕾")],
    _ARRIVE[1]: [(0, None, "刚进入斯科特哨站"), (1, "苍角", "食堂"), (2, "苍角", "罗兰")],
    _PHONE[0]: [(3, "Fairy", "电话录音"), (4, "电话录音", "怀斯塔学会的蕾"), (7, "蕾的录音", "斯科特哨站")],
    _PHONE[1]: [(0, None, "抵达了斯科特哨站"), (1, "苍角", "食堂"), (2, "苍角", "罗兰")],
    DESK[0]: [(4, "蕾", "式舆防卫战"), (6, "蕾", "防卫军军官罗兰")],
    DESK[1]: [(3, "罗兰", "失控的卡车"), (9, "罗兰", "挡住它"), (17, "罗兰", "蕾")],
    DESK[2]: [(0, "罗兰", "对空六课"), (1, "罗兰", "式舆防卫战"), (3, "苍角", "食堂提前开门")],
    DESK[3]: [(0, "罗兰", "前线阵地"), (1, "罗兰", "防卫军")],
    _PATROL[0]: [(0, "lead", "特殊补给")],
    _PATROL[1]: [(0, "罗兰", "发送信息"), (8, "罗兰", "区域巡防"), (9, "罗兰", "母盘和镀剂"), (17, "罗兰", "详情")],
    _PATROL[2]: [(0, "罗兰", "确认参与"), (4, "罗兰", "上次式舆防卫战合作之后"), (5, "罗兰", "明天"), (11, "lead", "埃珐")],
}


def outpost_order(index, quests, routes, tokens, messages=None):
    if tokens not in (_ARRIVE + DESK, _PHONE + DESK, DESK, _PATROL) or outpost_sources(index, token=tokens[0]) != tokens:
        return None
    result = dict(media=list(tokens), trigger_verified=False, runtime_order_verified=False)
    group = None
    if tokens == _PATROL:
        if (not _track(index, quests, PATROL, 100302001) or not _track(index, quests, (10020190,), 100302001)
                or quests[10020190]["description"] != quests[10021189]["description"]
                or any(index.steps[k]["city_targets"] != [102302] for k in (10020190, 10020191, 10020185))
                or _state(_single(index.steps[10020190], "activation")) !=
                dict(id=1040140185, kind=3014, step=100302000, state=3)):
            return None
        result.update(visit="patrol", steps=list(PATROL), separate=10020190)
        group = 1020005
    else:
        if not (desk := _desk(index, quests)):
            return None
        result.update(visit="desk", desk=desk, steps=desk["steps"])
        if tokens[:2] == _ARRIVE:
            result.update(visit="defense", steps=list(DEFENSE))
            group = 1020004
    try:
        if tokens[:2] == _PHONE:
            if not (intro := _phone(index, routes)):
                return None
            result.update(visit="phone", steps=list(INDEPENDENT), **intro)
        result["anchors"] = {t: verify_scene(index.media[t], routes, _PICKS[t]) for t in tokens}
        if "desk" in result:
            result["endings"] = roland_endings(index.media[DESK[1]], routes)
    except (ValueError, KeyError):
        return None
    if group and messages and (letter := outpost_letter(group, messages.get(group, ()))):
        result["letter"] = letter
    return result


def outpost_text(view, order, *, intro_only=False):
    """The two arrivals are alternatives. The patrol letter looks back at an earlier collaboration."""
    result = []
    visit = order["visit"]

    def scene(token, title):
        result.extend(_scene(view, token, title))

    if letter := order.get("letter"):
        result.extend([f"**{letter['name']}的私信**　*收到消息的具体时机待核实。*", "",
                       *letter_text(letter["routes"][view.side], detail=view.detail)])
    if visit == "patrol":
        result.extend(["*罗兰提到上次式舆防卫战的合作。这次他介绍的是区域巡防和军方补给。*", "",
                       "*以下按对话内容对照任务，具体触发时机待核实。*", ""])
        scene(_PATROL[0], "动身去斯科特哨站")
        scene(_PATROL[1], "罗兰介绍区域巡防")
        result.extend(["**了解区域巡防的任务详情**", ""])
        scene(_PATROL[2], "确认参加后，罗兰推荐调律工匠")
        return result
    if visit == "defense":
        scene(_ARRIVE[0], "收到蕾的消息后，准备去哨站")
        scene(_ARRIVE[1], "在哨站入口听见苍角问路")
    elif visit == "phone":
        result.extend(phone_step(view, order, INDEPENDENT[0]))
        result.extend(phone_step(view, order, INDEPENDENT[1]))
    if intro_only:
        return [*result, "*接着去找蕾，再向罗兰了解式舆防卫战。*", ""]
    result.extend(["**式舆防卫战 · 罗兰与作战桌**", "",
                   "先问罗兰，再到作战桌查看任务详情，最后回去向罗兰确认。", "",
                   "*以下按任务目标和对白内容对照，具体触发时机待核实。*", ""])
    for key in INDEPENDENT[2:6]:
        if key == INDEPENDENT[4]:
            result.extend(["**在作战桌查看任务详情**", ""])
        result.extend(desk_step(view, order, key))
    return result


def _scene(view, token, title):
    return view.dialogue(token, label=title + (f"　`{token}`" if view.detail else ""))


def phone_step(view, order, key):
    if key == INDEPENDENT[0]:
        lines = ["*录像店的来电和第二章的私信是两种开场，分开阅读。*", ""]
        if view.side in order["speaker_conflict"]:
            lines.extend(["*首句称呼哲，脚本也署名为哲。以下保留原文，发言人待核实。*", ""])
        return lines + _scene(view, _PHONE[0], "Fairy 播放蕾的电话录音")
    if key == INDEPENDENT[1]:
        return _scene(view, _PHONE[1], "抵达斯科特哨站，听见苍角问路")
    return []


def desk_step(view, order, key):
    """The same comparison can be read alongside either track, once per visit."""
    desk = order["desk"]
    if key == INDEPENDENT[2]:
        return _scene(view, DESK[0], "蕾把独立调查员推荐给防卫军")
    if key == INDEPENDENT[3]:
        lines = _scene(view, DESK[1], "第一次找罗兰 · 失控的卡车和式舆防卫战")
        if tip := desk.get("arrival"):
            lines.extend(["*两条回答都提到外援。下面是同一任务的转场提示，是否紧接着播放尚未核实。*", "",
                          "> " + tip["text"].replace("\n", "\n> "), ""])
        return lines + _scene(view, DESK[2], "苍角和罗兰谈起食堂")
    if key == INDEPENDENT[4]:
        lines = []
        if "teleport" in desk or "object" in desk:
            lines.extend(["*两条路线中任一条完成首次交谈，都能满足作战桌的入口条件。查看详情另有完成条件。*", ""])
        if view.detail:
            lines.extend(["步骤 `10021140` 和 `225050105` 都检查 `30120042`（`ID:43`），未核实写入时机。", ""])
        return lines
    if key == INDEPENDENT[5]:
        return _scene(view, DESK[3], "再找罗兰 · 关于前线阵地的交谈对照")
    return []
