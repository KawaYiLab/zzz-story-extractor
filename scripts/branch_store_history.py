"""Independent portal, tutorial window and shop event records in the city tables."""

from __future__ import annotations

from collections import defaultdict

from scripts.branch_city_history import EARLY
from scripts.branch_history import condition_ids, digest
from scripts.branch_state_history import _task_fields
from zzz_story.playback.city_route import require

# The first two windows have the same localized title but refer to different
# descriptions and movies. Neither the title nor the basename is a join key.
WINDOWS = (30300001, 999140501, 999123301, 999124201, 999125901, 999126101, 999126201,
           999140601, 999140602, 999140701, 999140702)
DESK = (10021139, 10021140, 10021141)
OTHER_DESK = (225050104, 225050105, 225050106)
STORES = (1001, 1011, 1031, 1091, 2002)


def _windows(records, get, version, rules):
    late = tuple(map(int, version.split("."))) >= (2, 6)
    fields = [1, 2, 3, 4, 8, 5] if late else [1, 2, 3, 4, 9, 5, 6]
    table = records(get("PopupWindowConfig"), fields)
    selected, terms = {}, {}
    for number, (group, kind, title, body, path, *expressions) in table.items():
        # Also search the unfiltered table for other uses of the desk and
        # team-selection conditions, including uses in a composite expression.
        if number not in WINDOWS:
            if not any("30120042" in e or "1130100017" in e for e in expressions):
                continue
            require(not any({30120042, 1130100017}.intersection(condition_ids(e)) for e in expressions),
                    f"发现新的作战桌或编队说明 {version}/{number}")
            continue
        require(title == f"PopUp_Title_{group}" and body and path.endswith(".usm"),
                f"说明页登记不完整 {version}/{number}")
        selected[number] = dict(group=group, kind=kind, title=title, body=body, path=path, fields=expressions)
        for expr in expressions:
            terms.update((n, rules[n]) for n in condition_ids(expr))
    require(set(selected) == set(WINDOWS), "说明页缺失")
    # Some older group references survive after the registration disappears.
    page = 2 if late else 5 if version in EARLY else 3
    register = records(get("NewbieGroup"), [page])
    groups = {int(args.removeprefix("GroupID:")) for kind, args, _, _ in terms.values() if kind == 3080}
    return dict(rows=selected, gates=terms, guide_pages={n: register.get(n, [None])[0] for n in sorted(groups)})


def _portals(records, get, version, state):
    late = tuple(map(int, version.split("."))) >= (2, 6)
    stores = records(get("StoreDefault"), [1, 5 if late else 12 if version in EARLY else 11,
                                           8 if late else 6 if version in EARLY else 15])
    slots = [5, 6] if late else [10, 16 if version in EARLY else 12]
    fields = records(get("TeleportConfig"), slots)
    result = {}
    for key, tag in ((2, 1006), (3, 2019), (7, 1011), (8, 1008), (1025, 1008), (1040, 1008),
                     (1014, 102201), (101401, 102201)):
        if key not in fields:
            continue
        target = state["teleports"][key]
        if state["defaults"] is not None:
            first = state["defaults"][tag]["first"]
            require(all(first[k] == target[k] for k in ("expression", "gates")),
                    f"传送与默认对象开放条件不同 {version}/{key}")
        controller, store = fields[key]
        result[key] = dict(tag=tag, controller=controller, store=store, section=target["section"],
                           position=target["position"], expression=target["expression"], gates=target["gates"])
    return dict(portals=result, controllers={i: stores[i][:2] for i in STORES},
                attendants={i: stores[i][2] for i in (1001, 1011)})


def _readers(quests, rules):
    """Keep the actual condition ID alongside semantically identical, unused rows."""
    selected = {n: term for n, term in rules.items() if tuple(term[:2]) in (
        (3012, "ID:43"), (3012, "ID:10"), (3117, "ID:19"), (3117, "ID:25"),
    )}
    readers = {n: [] for n in sorted(selected)}
    for key, row in quests.items():
        for field, expr in zip(("activation", "completion"), row[6:8], strict=True):
            for n in condition_ids(expr):
                if n in readers:
                    readers[n].append([key, field, expr])
    return {n: dict(rule=selected[n], uses=sorted(uses)) for n, uses in readers.items()}


def store_history(records, get, version, quests, rules, state):
    steps = [*DESK, 10020060, 10020050, 10020056, 10020073, 10020102, 10020254, 10020257, 10020259]
    steps.extend(n for n in (10021160, 10021210, 10021181, 10020045, 10021182, 10020123) if n in quests)
    steps.extend(n for n in OTHER_DESK if n in quests)
    awards = records(get("Achievement"), [1, 2, 5])
    checks = {n: r for n, r in awards.items() if "30120010" in r[2] or "1203012002" in r[2]}
    return dict(**_portals(records, get, version, state), windows=_windows(records, get, version, rules),
                tasks=_task_fields(quests, rules, steps), readers=_readers(quests, rules), achievements=checks)


def _events(records, get, version, text):
    """The store's voice alternatives and the sound on an interaction are separate tables."""
    first = version == "1.1"
    perform = records(get("StoreInteractPerform"), [1, 6 if first else 5, 2, 3, 4])
    sounds = records(get("CustomSoundEvent"), [1, 3])
    references = {}
    ramen = {}
    for key, (event, sound, actor, pose, parameter) in perform.items():
        if actor == 2019:
            ramen[key] = [event, pose, parameter, sound, sounds[sound][1] if sound else None]
            require(not sound or sounds[sound][0] == 10, "拉面店音频类型不符")
        if event.startswith(("Arcade_", "BuddyDIY_")):
            references[key] = [event, sound, sounds[sound][1] if sound else None]
            require(not sound or sounds[sound][0] == 10, "店铺交互音频类型不符")
    offset = 8 if first else 7
    signals = records(get("StoreActionTrigger"), [1, offset, offset + 1, offset + 2, 2, 3, 4])
    voices = records(get("MainCityStoreVoiceConfig"), [1])
    choices, actions = {}, {}
    for key, (event, store, voice, argument, actor, pose, parameter) in signals.items():
        if store == 1011 or actor == 2019:
            name = voices[voice][0] if voice else None
            require(store == 1011 and actor == 2019 and (not voice or name and name not in text),
                    "乔普师傅的店铺、角色或语音归属变化")
            actions[key] = [event, pose, parameter, argument, voice, name]
        if store not in (1031, 1091):
            continue
        name, = voices[voice]
        require(name and name not in text, "店铺语音新增原文或缺少资源名")
        choices[key] = [store, event, argument, voice, name]
    states = records(get("MainCityObjectState"), list(range(3, 9)))
    poses = {n: states[n] for n in sorted({r[1] for r in actions.values() if r[1]})}
    return dict(interactions=references, voices=choices, exit_sounds={k: sounds[k] for k in (100102, 100302)},
                ramen=dict(actions=actions, interactions=ramen, poses=poses))


def store_details(records, get, version, text, state):
    # Only the registered relative filename is needed to identify a movie.
    videos = defaultdict(list)
    for key, (path,) in records(get("VideoUSMEnc"), [1]).items():
        videos[path].append(key)
    windows = state["store_history"]["windows"]["rows"]
    pages = {}
    for key, row in windows.items():
        title, body = text[row["title"]], text[row["body"]]
        require(title and body, f"说明页没有对应原文 {version}/{key}")
        pages[key] = dict(title=title, content=digest(body), movies=videos[row["path"]])
    field = windows[999140501]["body"]
    zones = {k: [name, text[name]] for k, (name, body) in records(get("HBHadalZone"), [1, 2]).items()
             if body == field}
    mentioned = [k for k, (_, label) in zones.items() if label in text[field]]
    require(pages[999125901]["title"] == state["city_text"]["patrol"], "区域巡防任务和说明的版本不同")
    arrival = text["Chat_Chapter02_84_39"]
    require("打断了罗兰的话" in arrival and "对空六课苍角，前来报到" in arrival, "苍角报到的历史转场文字不符")
    require(text["TeleportName_03"] == text["InteractDes_1018"] == "拉面店"
            and text["TeleportName_02"] == "杂货店" and "乔普师傅" in text["QuestTarget_10020008"]
            and "杂货店" in text["QuestTarget_10020070"], "拉面店和杂货店入口文字不符")
    return dict(pages=pages, zones=zones, mentioned=mentioned, arrival=digest(arrival),
                grocery=[text["AchievementName_1001020"], text["AchievementDes_1001020"]],
                **_events(records, get, version, text))
