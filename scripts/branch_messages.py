"""Match historical message conditions to the independent 3.4 SMS audit."""

from __future__ import annotations

from collections import defaultdict

from scripts.branch_assets import SIDES
from scripts.branch_contact_history import GROUPS
from scripts.branch_history import BASELINE, digest
from scripts.branch_state_checks import _versions
from scripts.branch_state_history import state_reads
from zzz_story.clean import clean_text
from zzz_story.playback.city_letters import _source, read_letter
from zzz_story.playback.city_route import require
from zzz_story.playback.legacy_letters import (
    OUTPOST,
    SCRIPTS,
    customer_path,
    promotion_notice,
    reviewed_group,
    thread_order,
)
from zzz_story.playback.message_threads import MESSAGES
from zzz_story.sources.city_progress import thread_digest

# Other steps already have the text in the branch or in a night-time chat.
_ATTACHED = {10902: (10020255, "letters"), 10904: (10020278, "letters"),
             10501: (10020270, "available_letters"), 200014: (4025206, "invitations")}
_SUPPLEMENT = {10201: 10020146, 90201: 10020243, 90203: 10020307, 3020075: 10021163}


def branch_messages(reader, *, additional=()):
    result = defaultdict(list)
    if reader.has_member(MESSAGES):
        ids = {str(k): k for k in (*GROUPS, *SCRIPTS, *OUTPOST, *additional)}
        for row in reader.rows(MESSAGES):
            if row.get("thread_id") in ids:
                result[ids[row["thread_id"]]].append(row)
    return result


def isolated_threads(index, quests, source, messages):
    """Do not merge these entries with the messages owned by the 167 branch steps."""
    groups = source["state_checks"]["isolated_letters"]
    _versions(groups, "无归属任务私信", list(source["snapshots"]))
    result = []
    for key in (10020174, 4040142):
        group = reviewed_group(index, quests, key)
        require(group in SCRIPTS, f"独立目标或主城私信条件不符 {key}")
        item = thread_order(group, messages.get(group, ()))
        require(item, f"独立私信的原文、署名或跳转不符 {group}")
        versions = [v for g in groups if group in g["data"]["groups"] for v in g["versions"]]
        gates = [v for g in groups if g["data"]["access_fields"] for v in g["versions"] if v in versions]
        item.update(checked_by=key, condition=index.steps[key]["completion"]["terms"][0]["id"],
                    scripts=versions, access_fields=gates, text=[v for v in versions if v in source["counts"]],
                    order_verified=False)
        if group == 1040003:
            item.update(target_conflict=True, objectives=customer_path(index, quests), parallel=4045001,
                        gate=dict(step=1301010020, state=3, condition=1040140427,
                                  activation=1040140424, parent_read=40420, completion=1040890103))
        result.append(item)
    source["isolated_letters"] = result


def audit_thread(group, rows):
    """Check field order, identity and raw text separately. Some groups
    deliberately reuse one sent reply for two distinct button captions.
    """
    script = [_source(r) for r in rows]
    checksum = thread_digest(script)
    words = {}
    speakers = {}
    for row, fields in zip(rows, script, strict=True):
        require(row["thread_id"] == str(group) and row["config_id"] == fields[0]
                and row["section"] == fields[3] and row["sender_ids"] == fields[1:3]
                and fields[1] == fields[2], "私信的编号、段落或发送人不符")
        sender = fields[1]
        if sender:
            candidate, = row["sender_candidates"]
            actor = [candidate["id"], candidate["name_key"], candidate["name"]]
            require(sender == actor[0] and row["sender"] == actor[2]
                    and speakers.setdefault(sender, actor) == actor, "发送人名称不一致")
        require(sorted(k for k in fields[8:] if k) == sorted(r["source_key"] for r in row["references"]),
                "私信原文键与配置不同")
        for ref in row["references"]:
            key, value = ref["source_key"], ref["raw_text"]
            require(value and ref["status"] == "text" and words.setdefault(key, value) == value, "缺少私信原文")
            for side in SIDES:
                shown = (ref.get("text_variants") or {}).get(side, ref["text"])
                require(clean_text(value, side).text == shown, "私信视角文字不符")
    names = [speakers[n] for n in sorted(speakers)]
    return script, checksum, words, names


def _signature(group, rows, snapshots):
    script, checksum, words, names = audit_thread(group, rows)
    exact, prefix, matching = [], [], []
    for version, snapshot in snapshots.items():
        entry = snapshot["threads"][group]
        if entry["script_sha256"] == checksum and entry["rows"] == len(script):
            exact.append(version)
        elif (entry.get("prefix_sha256") == checksum and entry.get("tail") == 9020128
              and group == 90201 and entry["rows"] == len(script) + 1):
            prefix.append(version)
        if entry["words"] == digest([[k, words[k]] for k in sorted(words)]) and entry["speakers"] == names:
            matching.append(version)
    require(BASELINE in exact and BASELINE in matching and len(exact) + len(prefix) == len(snapshots),
            f"私信组的脚本或基线文字变化 {group}")
    return dict(group=group, script_sha256=checksum, rows=len(script), keys=len(words), speakers=names,
                same_script=exact, same_prefix=prefix, same_text_and_speakers=matching, trigger_verified=False)


def _projection(group, messages, registration, side):
    """Follow only explicit jumps. Keep a terminal pair with no configured
    successor visible without inventing a new section to make it readable.
    """
    rows = messages
    end = []
    link = dict(group=group, contact=registration["contact"], group_chat=registration["group_chat"])
    if group == 200014:
        link.update(name="安比", terminal=20001414)
    if group == 90201:
        notice = promotion_notice(messages)
        require(notice and registration["contact"] == 10026 and not registration["group_chat"], "晋升私信变化")
        return notice
    if group == 90203:
        last = messages[-1]
        require(_source(last)[:8] == [9020313, 0, 0, 8, 1, 0, 0, 0]
                and [r["role"] for r in last["references"]] == ["option_1", "option_2"]
                and messages[-2]["section"] == 8, "面谈回复已有新的去向")
        end = [
            dict(config=last["config_id"], section=8, choice=i, next=None, source_key=r["source_key"],
                 text=clean_text(r["raw_text"], side).text, depth=0, no_destination=True)
            for i, r in enumerate(last["references"], 1)
        ]
        rows = messages[:-1]
    if group == 3020075:
        # 10080 is a contact label. The records explicitly use 10060 in
        # both sender fields. Do not substitute the display name of 10080.
        require(link["contact"] == 10080 and {r["sender_ids"][0] for r in rows} == {0, 10060},
                "专业挑战室私信联系人或发送人变化")
        link["contact"] = 10060
    link["script_sha256"] = thread_digest([_source(r) for r in rows])
    result = read_letter(rows, link, {}, side)
    require(result and (not end or result[-1]["depth"] == 0 and result[-1]["config"] == 9020312),
            f"私信跳转不完整 {group}/{side}")
    return result + end


def _message_conditions(tasks, groups, outside):
    for i, block in enumerate(groups):
        for number, item in block["data"].items():
            if not item["gate"]:
                continue
            gates = {int(k): v for k, v in item["gates"].items()}
            require(state_reads(item["gate"], gates) == item["reads"], "私信开启条件不能复现")
            for _, key, state in item["reads"]:
                if key not in outside:
                    continue
                slot = tasks[key]["playback"].setdefault("message_conditions", [])
                data = dict(group=int(number), state=state, expression=item["gate"], gates=gates,
                            reads=item["reads"], trigger_verified=False)
                # Avoid merging through an observed removal.
                prior = next((r for r in slot if r["group"] == int(number)), None)
                if (prior and prior["versions"][-1] == groups[i - 1]["versions"][-1]
                        and all(prior[k] == value for k, value in data.items())):
                    prior["versions"].extend(block["versions"])
                else:
                    slot.append(dict(**data, versions=list(block["versions"])))


def attach_messages(index, tasks, source, outside, snapshots, messages, resources):
    groups = source["state_checks"]["contacts"]
    registrations = _versions(groups, "私信组", list(source["snapshots"]))
    _message_conditions(tasks, groups, outside)
    scripts = source["message_scripts"] = {}
    if not messages:
        return
    require(set(messages) == set(GROUPS), "历史私信对照缺少必要的消息组")
    for group in GROUPS:
        rows = messages[group]
        info = scripts[group] = _signature(group, rows, snapshots)
        reg = registrations[str(group)]
        if group not in _SUPPLEMENT and group not in _ATTACHED and group != 1025002:
            continue
        routes = {side: _projection(group, rows, reg, side) for side in SIDES}
        if group in _ATTACHED:
            key, field = _ATTACHED[group]
            entry, = [t for t in outside[key][field] if t["group"] == group]
            require(entry["script_sha256"] == info["script_sha256"] and entry["routes"] == routes,
                    f"任务中的私信正文或选项有差异 {group}")
            info["in_branch"] = key
        elif group == 1025002:
            for side in SIDES:
                effect = resources["perform:30205092"]["effects"][side]
                require(effect["message"]["group"] == group and effect["conditional"], "夜间私信的触发分支不符")
            info["in_chat"] = "perform:30205092"
        else:
            info.update(routes=routes, compared_at=_SUPPLEMENT[group])
            tasks[_SUPPLEMENT[group]]["playback"].setdefault("message_comparisons", []).append(group)
        if group in (10201, 90203):
            key = 10025257 if group == 10201 else 1399002110
            letter, = index.steps[key]["city_letters"]
            require(letter["script_sha256"] == info["script_sha256"] and letter["group"] == group,
                    "独立任务私信与主城记录不同")
    require(scripts[90201]["same_text_and_speakers"] == ["2.0", "2.4", "2.5"]
            and all(s["threads"][90201]["observations"] ==
                    ([] if v in scripts[90201]["same_text_and_speakers"] else ["Message_9020109", "Message_9020111"])
                    for v, s in snapshots.items()), "晋升通知关于观测数据的文字有变化")
