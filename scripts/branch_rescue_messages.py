"""Compare the three Tavis exchanges across contacts without turning copies into sends."""

from __future__ import annotations

from scripts.branch_assets import SIDES
from scripts.branch_contact_history import group_rows, script_rows
from scripts.branch_history import digest
from scripts.branch_messages import _projection, audit_thread
from zzz_story.playback.city_route import require
from zzz_story.sources.city_progress import message_scripts, thread_digest
from zzz_story.sources.legacy_tables import _table

# A comparison is keyed by the thread actually checked by the old route,
# or by the old return message. Only the first two have a task completion check.
COPIES = {10904: (10901, 20905, 20908), 10902: (20906,), 10903: (20907,)}
GROUPS = frozenset(COPIES).union(*COPIES.values())
CONTACTS = {10037: "Message_NPC23", 10040: "Message_NPC26", 10023: "Message_NPC10", 999: "",
            10157: "Message_NPC26", 10158: "Message_NPC23"}
NAMES = {"Message_NPC23": "塔维斯进货Q&A", "Message_NPC26": "塔维斯", "Message_NPC10": "Fairy"}
_TERMINAL = [1090123, 0, 0, 4, 3, 0, 0, 0, "", "", "", "", ""]


def _visible(number, rows):
    if number == 10901:
        require(rows and rows[-1] == _TERMINAL, "进货私信末尾出现对白或新操作")
        return rows[:-1]
    return rows


def _script(number, rows, count, joins):
    visible = _visible(number, rows)
    require(len(visible) == count and all(
        row[0] == number * 100 + i and row[1] == row[2] for i, row in enumerate(visible, 1)
    ), "搜救私信顺序、发送人或行数变化")
    choices = [row[3:8] for row in visible if row[4]]
    require(choices == [[s, 1, 0, s + 1, s + 1] for s in range(1, joins + 1)],
            "搜救私信两种回复的汇合位置变化")
    return visible


def compare_scripts(scripts, *, later):
    """Normalize only the sender ID known to move with the second contact."""
    expected = GROUPS if later else set(range(10901, 10905))
    require(scripts.keys() == expected, "搜救私信版本或组号变化")
    result = {}
    for original, copies in COPIES.items():
        count, joins = {10904: (22, 3), 10902: (12, 2), 10903: (11, 1)}[original]
        base = _script(original, scripts[original], count, joins)
        require({r[1] for r in base} == {0, 10040, 10023 if original == 10902 else 999}, "搜救私信成员不符")
        for n in (original, *copies):
            if n not in expected:
                continue
            rows = _script(n, scripts[n], count, joins)
            for source, copy in zip(base, rows, strict=True):
                sender = 10157 if n >= 20905 and source[1] == 10040 else source[1]
                require(copy[1:] == [sender, sender, *source[3:]], "同文私信的发送人、跳转或文本键变化")
            result[str(n)] = dict(rows=len(scripts[n]), script_sha256=thread_digest(scripts[n]),
                                  visible=count + joins, joins=list(range(2, joins + 2)))
    return result


def _groups(rows, npc, rules, *, later, gate_column):
    wanted = GROUPS if later else set(range(10901, 10905))
    contacts = {k: key for k, key in CONTACTS.items() if later or k not in (10157, 10158)}
    require({k: npc[k] for k in CONTACTS if k in npc} == contacts, "搜救私信联系人姓名键变化")
    selected = {k for k, row in rows.items() if k in GROUPS or row[0] in (10037, 10158)
                or {10030250, 12036701}.intersection(row[2] + row[3])}
    require(selected == wanted, "搜救私信的任务或联系人另有分组")
    result = {}
    for n in sorted(wanted):
        contact, chat, references, companion, *gate = rows[n]
        expected = {10902: "1040140040", 10903: "1040140041"}.get(n, "")
        require(contact == (10037 if n < 20000 else 10158) and chat == 1 and not references
                and companion == ([10030250] if n == 10901 else []) and gate == ([expected] if gate_column else []),
                "搜救私信入口、同伴任务或开启条件变化")
        result[str(n)] = dict(contact=contact, group_chat=True, companion=companion,
                              gate=gate[0] if gate_column else None)
    tests = {k: row for k, row in rules.items() if row[0] == 3061
             and any(f"LetterGroupID:{n}" in row[1].split("|") for n in GROUPS)}
    require(tests == {1040610012: [3061, "LetterGroupID:10904|Status:2", 1, 2],
                      1040610015: [3061, "LetterGroupID:10902|Status:2", 1, 2]},
            "存在新的搜救私信状态检查")
    for condition, step in ((1040140040, 10020259), (1040140041, 10020268)):
        require(rules[condition] == [3014, f"ID:{step}|State:3", 1, 2], "搜救私信开启条件变化")
    return result


def project(groups, scripts, npc, rules, *, later, gate_column, text):
    info = _groups(groups, npc, rules, later=later, gate_column=gate_column)
    checks = compare_scripts(scripts, later=later)
    words = {}
    if text is not None:
        require(all(text.get(k) == v for k, v in NAMES.items()), "搜救群聊或成员名称变化")
        for group in COPIES:
            keys = sorted({k for row in scripts[group] for k in row[8:] if k})
            require(keys and all(text.get(k) for k in keys), "缺少搜救私信原文")
            words[str(group)] = digest({k: text.get(k) for k in keys})
    return dict(registrations=info, scripts=checks, words=words)


def historical_letters(records, get, version, rules, text):
    ver = tuple(map(int, version.split(".")))
    npc = {n: key for n, (key,) in records(get("MessageNPC"), [2]).items()}
    return project(group_rows(records, get, version), script_rows(records, get, version, GROUPS), npc, rules,
                   later=ver >= (2, 5), gate_column=ver <= (2, 5), text=text)


def current_letters(data, text, rules):
    groups = {n: [r.number(7), r.number(9), list(r.numbers(23)), list(r.numbers(22)), r.text(3)]
              for n, r in _table(data, "MessageGroupConfig").items()}
    npc = {k: r.text(2) for k, r in _table(data, "MessageNPC").items()}
    return project(groups, message_scripts(data, GROUPS), npc, rules, later=True, gate_column=True, text=text)


def attach_letters(route, proof, messages, samples):
    """Display the return conversation once. A matching script cannot set its placement."""
    if not messages:
        return
    require(messages.keys() >= GROUPS, "搜救私信对照缺少必要的消息组")
    scripts, words, readings = {}, {}, {}
    for n in sorted(GROUPS):
        rows = messages[n]
        script, checksum, raw, senders = audit_thread(n, rows)
        expected = [[i, CONTACTS[i], NAMES.get(CONTACTS[i])] for i in sorted({r[1] for r in script if r[1]})]
        require(senders == expected and checksum == proof["scripts"][str(n)]["script_sha256"],
                "搜救私信与当前客户端脚本不符")
        scripts[n], words[n] = script, digest(raw)
    require(compare_scripts(scripts, later=True) == proof["scripts"], "搜救私信脚本不符")
    for base, copies in COPIES.items():
        for n in (base, *copies):
            require(words[n] == proof["words"][str(base)], "同文私信的原文变化")
            reg = proof["registrations"][str(n)]
            visible = messages[n][:len(_visible(n, scripts[n]))]
            for side in SIDES:
                result = _projection(n, visible, reg, side)
                projection = [{k: v for k, v in row.items() if k != "config"} for row in result]
                require(len(result) == proof["scripts"][str(n)]["visible"]
                        and readings.setdefault((base, side), projection) == projection, "私信可选回复、署名或发送内容不符")
                if n == 10903:
                    route.setdefault("return_letter", {}).setdefault("routes", {})[side] = result
    route["return_letter"].update(group=10903, condition=1040140041, step=10020268, state=3,
                                  completion=1040890013, kind=3089, trigger_verified=False)
    route["parallel_letters"] = dict(
        comparisons=[dict(group=k, copies=list(v), **proof["scripts"][str(k)]) for k, v in COPIES.items()],
        contact=10037, other_contact=10158, companion=10030250, terminal=1090123, text_samples=samples,
        placement_verified=False,
    )
