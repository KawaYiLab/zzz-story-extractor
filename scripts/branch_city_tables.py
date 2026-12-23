"""Compare city objectives and registrations independently of localized script samples."""

from __future__ import annotations

import json
from dataclasses import dataclass

from scripts.branch_assets import ONGOING
from scripts.branch_history import DATA, digest
from zzz_story.playback.city_route import require

PROJECTION = DATA / "city_catalog.json"
SEARCH = {4070205: (407022, 1303110014), 4070206: (407024, 1303110016)}
TIPS = (110701015, 110701016, 110701017, 110701047, 110701018, 110701048, 110701044)


@dataclass
class CityTables:
    tasks: dict
    objects: dict
    poses: dict
    actions: dict
    sections: dict | None
    graphs: dict | None
    modes: dict | None
    tips: dict
    perform: dict


def read_city(records, get, version):
    ver = tuple(map(int, version.split(".")))
    early, late = ver <= (1, 2), ver >= (2, 6)
    task_fields = [2, 6, 10, 11, 15, 25] if early else [1, 3, 5, 6, 15, 16] if late else [2, 6, 10, 11, 32, 33]
    object_fields = [1, 2, 24, 5] if early else [1, 2, 20] if late else [1, 2, 23, 39]
    raw = get("MainCityQuest")
    tasks = records(raw, task_fields)
    sections = None if late else records(raw, [27, 26, 19] if early else [31, 34, 18])
    graphs, modes, tips = None, None, {}
    if ver >= (1, 7):
        graphs = records(get("MainCityGraphConfig"), [1, 2, 3, 4, 5])
        modes = records(get("MainCityGameplayMode"), [1, 3] if late else [1, 7, 5])
        tips = records(get("OngoingTipsConfig"), [2, 3, 4], primary=(0, 1))
    return CityTables(tasks, records(get("MainCityObject"), object_fields),
                      records(get("MainCityObjectState"), range(3, 12)),
                      records(get("InteractData"), [1 if late else 2]), sections, graphs, modes, tips,
                      records(get("Perform"), [1, 2, 3]))


def catalog():
    return json.loads(PROJECTION.read_bytes())


def tip_rows(tips):
    """Retain exact speaker, text and voice keys. Only the numeric position orders a line."""
    selected = {n: [] for n in TIPS}
    for (n, position), row in sorted(tips.items()):
        if n in selected:
            require(type(position) is int and position == len(selected[n]) + 1 and len(row) == 3 and all(row),
                    "寻找塞蕾娜的沿途对白位置、署名或语音缺失")
            selected[n].append([position, *row])
    require(all(selected.values()), "寻找塞蕾娜的沿途对白组不全")
    return selected


def check_search(city, quests, rules, outside):
    relevant = {*outside, *SEARCH}
    # Inspect owners of the same script and owners of the same graph even
    # when the owner points outside our reading scope.
    names = {f"Chapter070_{k}" for k in SEARCH}
    graphs = {n: r for n, r in city.graphs.items() if relevant.intersection(r[2]) or r[4] in names}
    expected = {g: ["", "", [k], [106], f"Chapter070_{k}"] for k, (g, _) in SEARCH.items()}
    require(graphs == expected, "路线外任务或寻找塞蕾娜的运行图绑定变化")
    modes = {n: r for n, r in city.modes.items() if graphs.keys() & set(r[1])}
    require(modes == {g: [2, [g]] + ([[106]] if city.sections is not None else []) for g in graphs},
            "寻找塞蕾娜的玩法、区域或运行图归属变化")
    for k, (g, condition) in SEARCH.items():
        links = [[4070204], [4070207]] if k == 4070205 else [[], []]
        require(quests[k][4:] == [*links, "", str(condition)]
                and rules[condition] == [3311, f"hall_game_id:{g}", 1, 2]
                and city.tasks[k] == [3, f"QuestTarget_{k}", 106, 40702, [], []],
                "寻找塞蕾娜的任务链、目标或玩法完成条件变化")
    return tip_rows(city.tips)


def registration_changes(scripts, perform, tips):
    registrations = {**perform, **{n: [[p, key] for p, _, key, _ in tips[n]] for n in ONGOING if n in tips}}
    missing, different, unknown = [], {}, []
    for n, (signature, *_) in scripts.items():
        if n in ONGOING and not tips:
            unknown.append(n)
        elif n not in registrations:
            missing.append(n)
        elif digest(registrations[n]) != signature:
            different[str(n)] = registrations[n]
    return dict(absent=sorted(missing), changed=different, unavailable=sorted(unknown),
                same=len(scripts) - len(missing) - len(different) - len(unknown))


def historical_city(city, quests, rules, outside, scripts, current, text):
    keys = outside.intersection(quests)
    require(keys == outside.intersection(city.tasks) and set(current["tasks"]) == {str(k) for k in outside},
            "主城和任务表的路线外范围不同")
    require(all(city.tasks[k] == current["tasks"][str(k)] for k in keys), "路线外任务的目标、区域或委托变化")
    tags = {tag for k in keys for tag in city.tasks[k][-1]}
    poses = {city.objects[t][2] for t in tags if city.objects[t][2]}
    actions = {int(k) for k in current["actions"]}
    require(all(city.objects[t][:3] == current["objects"][str(t)][:3] for t in tags)
            and all(city.poses[k] == current["poses"][str(k)] for k in poses)
            and all(city.actions[k] == current["actions"][str(k)] for k in actions),
            "路线外目标对象、初始姿态或选项名称键变化")
    defaults = city.sections is not None
    mentions = None
    if defaults:
        require(all(city.sections[k][:2] == current["sections"][str(k)][:2] for k in keys)
                and all(city.objects[t][3] == current["objects"][str(t)][3] for t in tags),
                "路线外区域列表、附加数组或默认交互变化")
        mentions = {str(k): int(city.sections[k][2]) for k in sorted(keys) if city.sections[k][2]}
    state = dict(steps=len(keys), targeted=sum(bool(city.tasks[k][-1]) for k in keys),
                 objects=len(tags), poses=len(poses), action_keys=len(actions), defaults=defaults, mentions=mentions,
                 graphs=city.graphs is not None)
    tips = {}
    if state["graphs"]:
        tips = check_search(city, quests, rules, outside)
        require({str(k): v for k, v in tips.items()} == current["tips"], "寻找塞蕾娜的沿途对白登记变化")
        if text is not None:
            require(tip_text(tips, text) == current["tip_text"], "寻找塞蕾娜的署名或原文变化")
    else:
        require(not set(SEARCH).intersection(quests), "出现寻找任务但缺少主城运行图表")
    return dict(city_samples=state, scene_registrations=registration_changes(scripts, city.perform, tips))


def tip_text(tips, text):
    pairs = [[text.get(actor), text.get(key)] for n in TIPS for _, actor, key, _ in tips[n]]
    require(len(pairs) == 29 and all(a and k for a, k in pairs), "寻找塞蕾娜的原文或角色名不完整")
    return digest(pairs)
