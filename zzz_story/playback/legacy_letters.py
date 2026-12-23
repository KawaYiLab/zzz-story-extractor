"""Review isolated city objectives without assigning a parent or inventing a task edge."""

from __future__ import annotations

from ..clean import clean_text
from ..sources.city_progress import thread_digest
from ..sources.reviewed import digest
from .branch_progress import _single, _state
from .city_goals import linear_objectives, matches_objective
from .city_letters import _source, read_letter
from .city_travel import _adjacent
from .message_threads import MESSAGES

# Exact scripts are checked against the pinned MessageConfig rows when rebuilding history.
# The contact on the thread and the actor on the individual messages are distinct fields.
SCRIPTS = {
    99007: (10026, 10033, "薛帕德",
            "d47b097b166dca2274fc3b77b82d34d8ab55f7968005294fa68044482679c717",
            "13f49bef2c4e7c1123864f540e76fbf70090bfe73c89ef196b915fa0af47c637"),
    1040003: (10114, 10114, "月城柳",
              "8098fd2cf936e235da2eacc7126ef8fcd28b1ed3204488a0e2f398094c8688db",
              "f156f3ea4fa89b6d468a86d4007948ffdbef45e3528239bc25ef172d62d2c695"),
}
ISOLATED = {
    10020174: (1040610016, 3061, "LetterGroupID:99007|Status:2"),
    10020175: (1071040040, 3107, "QuestID:122810101"),
    4040142: (1040610031, 3061, "LetterGroupID:1040003|Status:2"),
    4040143: None,
}
OUTPOST = {
    1020004: (10090, "蕾", "17287f3a34ff0e9cf5987906c99c6069299e8c40e3d5a0129cb6497437c6b8ce",
              "2f5485cc594aa1df109498c9ded75bb06ddb831715199cba4bbde3a2bafb48cc"),
    1020005: (10097, "罗兰", "959f1ac344e27120a1e365c3c2e1461a512469f2c9122f65f1f0285bf0dc8298",
              "efde7c5a1a0742a22853fc4a3cccb9b866d6b419497932f547d1adcdc51f25c7"),
}
_TABLES = ("MessageConfig", "MessageGroupConfig", "MessageNPC", "SpecialQuest")
_IDENTITY = "df880be03cf2d33d7b551c8e0010482c65c3ee46c75c58d1f37f470df677553a"


def _isolated(index, quests, key):
    q = quests.get(key, {})
    if (q.get("id") != key or q.get("kind") != 5 or q.get("previous") != [] or q.get("next") != []
            or q.get("target_key") != f"QuestTarget_{key}" or q.get("description_key") != f"QuestDesc_{key}"
            or not q.get("target") or not q.get("description")):
        return False
    step = index.steps.get(key)
    if not step:
        return ISOLATED[key] is None
    path = step.get("city_path", {})
    term = _single(step)
    return (not step.get("parent") and not step.get("subquests") and not step.get("city_events")
            and path.get("previous") == path.get("next") == [] and not step["activation"]["expression"]
            and path.get("label_key") in (q["target_key"], f"MainCityQuestDescText_{key}")
            and (term.get("id"), term.get("kind"), term.get("arguments")) == ISOLATED[key])


def customer_path(index, quests):
    """The interlude and the letter's intermediate check both read the same parent, not each other."""
    steps = index.steps
    members = [k for k, t in steps.items() if t.get("parent") == 40420]
    if len(members) != 7 or steps.get(4045001, {}).get("parent") != 40450:
        return []
    track = linear_objectives(index, members)
    if (track != list(range(4042001, 4042008))
            or any(not matches_objective(index, quests, k, legacy=True) for k in track)
            or steps[track[-1]].get("city_targets") != [1017]
            or steps[4045001].get("city_path", {}).get("previous") != []
            or steps[4045001].get("city_path", {}).get("next") != []):
        return []
    for key, parent, condition in ((track[0], 40401, 1040140391), (4045001, 40420, 1040140424),
                                   (1301010020, 40420, 1040140424)):
        if _state(_single(steps.get(key, {}), "activation")) != dict(
            step=parent, state=3, kind=3014, id=condition
        ):
            return []
    return track


def reviewed_group(index, quests, key):
    """Keep two unrelated comparisons independent. In particular, a matching title never selects a letter."""
    if key not in ISOLATED and key not in (1301010020, 4042007, 40420, 4045001):
        return None
    sources = index.diagnostics.get("data", {}).get("tables", {})
    season = index.diagnostics.get("season_one", {})
    if (season.get("status") != "checked"
            or digest([sources.get(t, {}).get("sha256") for t in _TABLES]) != _IDENTITY):
        return None
    if key in (10020174, 10020175):
        mission = quests.get(122810101, {})
        if (all(_isolated(index, quests, k) for k in (10020174, 10020175))
                and mission.get("kind") == 3 and mission.get("name") == "资质考核·外围"
                and "「牧羊人」" in quests[10020174]["target"] and "零号空洞" in quests[10020175]["target"]):
            return 99007
        return None
    gate = index.steps.get(1301010020, {})
    if (all(k in index.steps and k in quests for k in (4040141, 4040130, 4042007))
            and all(_isolated(index, quests, k) for k in (4040142, 4040143))
            and quests[4040142]["target"] == quests[4040143]["target"] == "查看凯撒发来的信息"
            and _adjacent(index.steps, 4040141) == 4040130
            and quests[4040141]["next"] == [4040130] and quests[4040130]["previous"] == [4040141]
            and 40420 in season["entries"] and customer_path(index, quests)
            and quests.get(40420, {}).get("name") == "悠然插曲·意外的新顾客"
            and not gate.get("parent") and not gate["city_path"]["previous"] and not gate["city_path"]["next"]
            and _single(gate) == dict(id=1040890103, kind=3089, arguments="")):
        return 1040003
    return None


def _same_words(rows, words, *, variants=False):
    raw = {}
    for row in rows:
        for ref in row["references"]:
            key, value = ref["source_key"], ref["raw_text"]
            shown = ref.get("text_variants") or {}
            if (not value or raw.setdefault(key, value) != value or (shown and not variants)
                    or any(clean_text(value, s).text != shown.get(s, ref["text"]) for s in ("F", "M"))):
                return False
    return digest(sorted(raw.items())) == words


def outpost_letter(group, rows):
    """The contact and each explicit reply are checked. There is no verified sending gate."""
    contact, name, signature, words = OUTPOST[group]
    if not _same_words(rows, words, variants=True):
        return None
    link = dict(group=group, contact=contact, script_sha256=signature)
    routes = {s: read_letter(rows, link, {}, s) for s in ("F", "M")}
    for side, salutation in (("F", "小姐"), ("M", "先生")):
        lines = routes[side]
        if (not lines or not lines[0]["text"].startswith("独立调查员" + salutation)
                or {r["sender"] for r in lines if "sender" in r} != {name}):
            return None
    return dict(**link, name=name, routes=routes, trigger_verified=False)


def promotion_notice(rows):
    """This earlier contact no longer names a task. The final sticker has no dialogue."""
    if len(rows) != 17 or not _same_words(rows, "876a36f6663732a41b04f63809c0cec6e7d91ef70eb6767635e85fc1ad4d3798"):
        return None
    last = rows[-1]
    script = [_source(r) for r in rows]
    if (thread_digest(script) != "a7180a419f99bf943e8606c54e8114e70582860e89b1d0546e1f153b8687d3ea"
            or last["config_id"] != 9020117 or last["section"] != 10 or last["thread_id"] != "90201"
            or last["references"] or last["sender_ids"] != [10026, 10026] or last["sender"] != "「牧羊人」"
            or "UI/Sprite/A1DynamicLoad/IconEmoji/UnPacker/IconEmoji03.png" not in last["config_row"].values()):
        return None
    link = dict(group=90201, contact=10026, script_sha256=thread_digest(script[:-1]))
    route = read_letter(rows[:-1], link, {}, "F")
    if (not route or route != read_letter(rows[:-1], link, {}, "M")
            or {r["sender"] for r in route if "sender" in r} != {"「牧羊人」"}):
        return None
    return route


def thread_order(group, rows):
    """Read explicit per-branch jumps, checking the full text and sender before displaying a name."""
    contact, sender, name, script, words = SCRIPTS[group]
    link = dict(group=group, contact=sender, script_sha256=script)
    if not _same_words(rows, words):
        return None
    route = read_letter(rows, link, {}, "F")
    if not route or route != read_letter(rows, link, {}, "M") or {r["sender"] for r in route if "sender" in r} != {name}:
        return None
    return dict(group=group, contact=contact, sender=sender, name=name, script_sha256=script, route=route,
                trigger_verified=False)


def thread_note(group):
    if group == 99007:
        return ("任务写的是「牧羊人」，私信署名为薛帕德。两种顾虑都得到回应。"
                "选「好吧，我相信你」会多收到一条关于资格和身份安全的保证，随后两种选择都收到发送测试资料的答复。")
    return ("《意外的新顾客》完成后，《幕间余韵》和一个独立步骤都满足开启条件。"
            "月城柳的私信还要等这个步骤完成。没有证据表明回店休息就会立即收到信。")


def letter_context(index, quests, reader, key, *, dialogue, detail):
    """An unrelated checklist label can explain a misleading hit but must never own the reply."""
    if not (group := reviewed_group(index, quests, key)):
        return [], None
    if key == 10020175:
        lines = ["目标是用空洞深潜系统进入零号空洞，完成条件指向《资质考核·外围》。"
                 "本步没有父任务，也没有从牧羊人的私信接入的任务指针。"]
        if detail:
            lines.append("条件 `1071040040` 检查 `QuestID:122810101`。清单中的 `1228010102` 不是这项委托的编号。")
        return lines, None
    if key in (4040142, 4040143):
        lines = ["有两个同名目标，均未标明父任务，也没有前后步骤。"
                 "其中一项检查的私信由月城柳发出，另一项没有这条检查。两项都不能用作凯撒发信的依据。",
                 "《火狱骑行》的任务指针从“与治安官谈谈”直接通向“继续完成「火狱骑行」”。"]
        if detail:
            lines.append("`4040142` 的条件 `1040610031` 检查消息组 `1040003` 状态 2。"
                         "`4040143` 无此条件。两步只出现在父任务清单的这处间隔内。")
        return lines, None
    lines = []
    if group == 99007:
        lines.append("本步要求回复牧羊人。没有标明父任务，也未连接到使用空洞深潜系统的目标。")
        if detail:
            lines.append("条件 `1040610016` 检查消息组 `99007` 状态 2。联系人为 `10026`，来信署名为 `10033`。")
    else:
        lines.append(thread_note(group))
        if detail:
            lines.append("`1301010020` 的开启条件检查 `40420` 状态 3，完成条件为 `1040890103`。"
                         "消息组 `1040003` 的入口条件 `1040140427` 检查 `1301010020` 状态 3。")
    letter = None
    if dialogue and reader.has_member(MESSAGES):
        rows = [r for r in reader.rows(MESSAGES) if r.get("thread_id") == str(group)]
        letter = thread_order(group, rows)
        if not letter:
            lines.append("私信正文或分支未通过核对。")
        elif group == 99007:
            lines.append(thread_note(group))
    return lines, letter
