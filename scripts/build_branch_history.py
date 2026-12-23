"""Rebuild the compact branch-history projection from pinned public game tables.

Offline by default. Only this maintenance command needs historical FileCfg
and TextMap files. Exports use the checked-in projection and never fetch data.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.branch_assets import EXITS, historical_scenes, reviewed, transition_record  # noqa: E402
from scripts.branch_catalog import catalog_details, catalog_state  # noqa: E402
from scripts.branch_city_history import city_state, city_text  # noqa: E402
from scripts.branch_city_tables import catalog as city_catalog  # noqa: E402
from scripts.branch_city_tables import historical_city, read_city  # noqa: E402
from scripts.branch_consumers import collect_readers, reader_variants  # noqa: E402
from scripts.branch_contact_history import (  # noqa: E402
    TRIAL,
    VISIT,
    isolated_letters,
    message_groups,
    message_scripts,
    outpost_history,
    time_controls,
    trial_state,
    visit_chats,
    visit_state,
)
from scripts.branch_detours import detour_catalog, detour_city, detour_state  # noqa: E402
from scripts.branch_guide_history import (  # noqa: E402
    guide_history,
    guide_nodes,
    guide_words,
    historical_tips,
    reviewed_guides,
)
from scripts.branch_history import BASELINE, DATA, condition_ids, digest  # noqa: E402
from scripts.branch_level_history import level_history  # noqa: E402
from scripts.branch_meeting import check_historical_meeting  # noqa: E402
from scripts.branch_rescue_catalog import check_sample, reviewed_catalog  # noqa: E402
from scripts.branch_rescue_history import historical_rescue  # noqa: E402
from scripts.branch_state_history import (  # noqa: E402
    CHAPTER3_GOALS,
    RELATED,
    city_objects,
    collect_state,
    condition_table,
    grouped_states,
)
from scripts.branch_store_history import store_details, store_history  # noqa: E402
from scripts.branch_visit_state import visit_history  # noqa: E402
from zzz_story.sources.city_objectives import _QUEST_TRANSFORM  # noqa: E402
from zzz_story.sources.partner_shop import reviewed_shop  # noqa: E402

# Zero-based JSON field positions, reviewed only for the pinned builds.
# JSON property names change between versions. Never infer a field by matching
# a task number or by trusting the layout of an unverified file.
GUIDES = (8, 30, 53, 54, 71, 72, 73, 80, 97, 141, 202)
LETTERS = (10902, 10904, 3020075, 1010002)
RAW = "https://raw.githubusercontent.com/malu-no996/ZenlessData"


def source(cache, version, ref, table, download):
    name = f"{table}TemplateTb.json"
    folder = "TextMap" if table.startswith("TextMap") else "FileCfg"
    if table == "ConfigNewbie":
        name = "ConfigNewbie.json"
        folder = "Data/UI" if tuple(map(int, version.split("."))) >= (1, 7) else "Data"
    path = cache / version / name
    if path.is_file():
        raw = path.read_bytes()
    elif download:
        url = f"{RAW}/{ref['commit']}/{folder}/{name}"
        response = requests.get(url, timeout=(10, 120))
        response.raise_for_status()
        raw = response.content
    else:
        raise FileNotFoundError(f"缺少历史表 {path}，可使用 --download 下载固定版本")
    if hashlib.sha256(raw).hexdigest() != ref["sha256"][table]:
        raise ValueError(f"历史表 SHA-256 不符 {version}/{table}")
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    return json.loads(raw)


def records(payload, slots, *, primary=0):
    if not isinstance(payload, dict) or len(payload) != 1:
        raise ValueError("历史表的外层结构发生变化")
    rows = next(iter(payload.values()))
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
        raise ValueError("历史表缺少记录")
    schema = tuple(rows[0])
    fields = [schema[pos] for pos in slots]
    composite = isinstance(primary, tuple)
    identifiers = [schema[i] for i in primary] if composite else [schema[primary]]
    result = {}
    for row in rows:
        parts = tuple(row[name] for name in identifiers)
        key = parts if composite else parts[0]
        if tuple(row) != schema or not all(type(i) is int for i in parts) or key in result:
            raise ValueError(f"历史表存在重复编号或不一致的字段 {key}")
        result[key] = [row[field] for field in fields]
    return result


def quest_rows(payload, version):
    if version in ("1.1", "1.2"):
        positions = [9, 11, 12]
    elif tuple(map(int, version.split("."))) <= (2, 5):
        positions = [18, 9, 10]
    else:
        positions = [13, 7, 8]
        if version != "2.6":
            positions.append(17)
    data = records(payload, [1, 2, 3, 4, *positions])
    following = defaultdict(list)
    # Invert the complete table BEFORE restricting to the selected scope.
    # A second successor outside the scope must still prevent a linear join.
    for key, row in data.items():
        previous = row[4]
        if not isinstance(previous, list) or len(set(previous)) != len(previous):
            raise ValueError(f"历史任务前置异常 {version}/{key}")
        for parent in previous:
            following[parent].append(key)
    for key, row in data.items():
        after = sorted(following[key])
        if len(row) == 8 and sorted(row.pop()) != after:
            raise ValueError(f"历史任务双向连接不一致 {version}/{key}")
        row[4] = sorted(row[4])
        row.insert(5, after)
    return data


def details(get, records_city, version, keys, quests, text):
    city = {
        k: [label, parent, kind, section, targets, missions, records_city.sections[k][2], records_city.sections[k][0]]
        for k, (kind, label, section, parent, missions, targets) in records_city.tasks.items()
    }
    check_historical_meeting(city, text)
    result, identity, titles, objectives = {}, {}, {}, {}
    for key in sorted(keys.intersection(quests)):
        q = quests[key]
        label, parent, kind, section, targets, missions, hint, sections = city[key]
        if q[1] != 5 or (hint and not hint.isdecimal()):
            raise ValueError(f"主城任务字段不符 {version}/{key}")
        identity[key] = [*q[:4], label, parent or None, targets]
        if targets:
            if type(kind) is not int or type(section) is not int or not isinstance(sections, list):
                raise ValueError(f"历史任务区域字段不符 {version}/{key}")
            objectives[key] = [kind, section, sections]
        result[key] = [*q[4:], missions, int(hint) if hint else None]
        titles[key] = " ".join(text.get(q[3], "").split())
    related = {}
    for key in RELATED:
        label, parent, _, _, targets, *_ = city[key]
        q = quests[key]
        related[key] = [label, parent, targets, *[digest(" ".join(text.get(f, "").split())) for f in q[2:4]]]
    catalog = catalog_details(city, quests, text)
    catalog.update(detour_catalog(city, quests, text))
    for key in CHAPTER3_GOALS:
        label, parent, kind, section, targets, missions, hint, sections = city[key]
        q = quests[key]
        catalog[key] = dict(
            label=label, parent=parent, targets=targets, missions=missions, mentioned=int(hint) if hint else None,
            objective=[kind, section, sections], description=digest(text[q[2]].strip()), target=digest(text[q[3]].strip()),
        )
    for key in (*VISIT, *TRIAL):
        if key not in quests:
            continue
        _, parent, _, _, targets, missions, hint, _ = city[key]
        catalog[key] = dict(parent=parent, targets=targets, missions=missions, mentioned=int(hint) if hint else None,
                            target=digest(text[quests[key][3]].strip()))
    chats = visit_chats(records, get, city, text, version, quests)
    return identity, result, titles, objectives, related, catalog, chats


def references(get, version, tasks, raw):
    guides = records(get("NewbieGroup"), [2, 5 if version == "1.1" else 3])
    messages = records(get("MessageGroupConfig"), [3, 5, *((16, 17) if version == "1.1" else (17, 16))])
    guides = {i: guides[i] for i in GUIDES if i in guides}
    messages = {i: messages[i] for i in LETTERS}
    used = {i for row in tasks.values() for expr in row[2:4] for i in condition_ids(expr)}
    for key in used:
        kind, args, _, _ = raw[key]
        if kind == 3080 and int(args.removeprefix("GroupID:")) not in guides:
            raise ValueError(f"引导缺少对应组 {version}/{key}")
        if kind == 3061 and int(args.split("|")[0].removeprefix("LetterGroupID:")) not in messages:
            raise ValueError(f"私信缺少对应组 {version}/{key}")
    for entry in (*guides.values(), *messages.values()):
        used.update(condition_ids(entry[0]))
    return guides, messages, {k: raw[k] for k in sorted(used)}


def delta(previous, current):
    return {key: current.get(key) for key in sorted(previous.keys() | current.keys())
            if current.get(key) != previous.get(key)}


def historical_playback(get, city, version, shared, text, scripts, outside, catalog):
    # Grace appears beside Koleda in the workshop script but is not a quest target.
    tags = {tag for task in shared.values() for tag in task[-1]} | {201024, 201025, 203033}
    tags.update(tag for obj in catalog.values() for tag in obj.get("targets", ()))
    objects = city_objects(city, tags, text)
    raw = records(get("TransitionConfig"), [4, 5, 6, 7])
    tips = records(get("LoadingPageTips"), [3, 5])
    transitions = {}
    for key, (kind, tip, enabled, position) in raw.items():
        match = _QUEST_TRANSFORM.fullmatch(position)
        if key not in EXITS and not (match and int(match[1]) in outside):
            continue
        page, source = tips.get(tip, (None, None))
        if kind == 2 and page == 4 and source:
            transitions[key] = transition_record(enabled, position, tip, source, text.get(source))
        else:
            transitions[key] = transition_record(enabled, position)
    graphs, modes = {}, {}
    if city.graphs is not None:
        graphs = {k: row for k, row in city.graphs.items() if outside.intersection(row[2])}
        modes = {k: [areas, ids] for k, (_, ids, areas) in city.modes.items() if graphs.keys() & set(ids)}
    scenes = historical_scenes(city, text, scripts)
    sample = check_sample(city.perform, text, raw, tips)
    if sample != reviewed_catalog()["comparison"]:
        raise ValueError(f"搜救演出与当前对照样本不同 {version}")
    for side, key in (("F", "MainChat_Chapter025_0064_01F"), ("M", "MainChat_Chapter025_0064_01")):
        if key != scripts[30205064][2][side][0] or key not in text:
            raise ValueError("18 号邦布开场台词缺失")
    return dict(
        **objects, transitions=transitions, graphs=graphs, modes=modes, scenes=scenes,
        openings={30205064: [digest(text[scripts[30205064][2][side][0]]) for side in ("F", "M")]},
        descriptions={k: digest(" ".join(text.get(q[2], "").split())) for k, q in shared.items()},
    )


def project(cache, outside, *, download=False):
    refs = json.loads((DATA / "versions.json").read_bytes())
    scripts = reviewed()
    guide_scripts = reviewed_guides()
    neighbors, snapshots = set(), {}
    latest = None
    for version, ref in refs.items():
        if not re.fullmatch(r"[0-9]\.[0-9]", version) or not re.fullmatch(r"[a-f0-9]{40}", ref["commit"]):
            raise ValueError(f"无效的版本标记 {version}")
        quests = quest_rows(source(cache, version, ref, "QuestConfig", download), version)
        for k in outside.intersection(quests):
            neighbors.update(quests[k][4])
            neighbors.update(quests[k][5])
        snapshots[version] = quests
    boundary = neighbors - outside
    keys = outside | boundary
    identity, conditions, data, sources, evidence = {}, {}, {}, {}, {}
    consumers, unresolved = {}, {}
    rescue = reviewed_catalog()
    client = city_catalog()
    shop = reviewed_shop()
    for version, ref in refs.items():
        def get(table):
            return source(cache, version, ref, table, download)

        raw = condition_table(records, get, version)
        missing = []
        reads = collect_readers(snapshots[version], raw, outside, unresolved=missing)
        consumers[version] = ({k: q[6:8] for k, q in snapshots[version].items()}, reads, raw)
        if missing:
            unresolved[version] = missing
        evidence[version] = collect_state(records, get, version, ref, snapshots[version], raw, outside)
        city = read_city(records, get, version)
        text = get("TextMap") if "TextMap" in ref["sha256"] else None
        if text is not None and "TextMapOverwrite" in ref["sha256"]:
            text.update(get("TextMapOverwrite"))
        evidence[version].update(historical_city(city, snapshots[version], raw, outside, scripts, client, text))
        evidence[version].update(historical_rescue(records, get, version, city, snapshots[version], raw,
                                                   rescue["client"], text))
        evidence[version]["agent"] = catalog_state(records, get, version, snapshots[version], raw)
        evidence[version]["contacts"] = message_groups(records, get, version, raw, outside)
        evidence[version]["isolated_letters"] = isolated_letters(records, get, version, snapshots[version], raw, city, text)
        evidence[version]["outpost"] = outpost_history(records, get, version, snapshots[version], raw, text)
        evidence[version]["visit"] = visit_state(records, get, version, snapshots[version], raw)
        evidence[version]["visit_followup"] = visit_history(
            records, get, version, city, snapshots[version], raw, text, shop["client"])
        ui = guide_history(records, get, version, snapshots[version], raw, guide_scripts)
        evidence[version]["guide_history"] = ui
        layouts = guide_nodes(get("ConfigNewbie"), ui, guide_scripts)
        evidence[version]["guide_nodes"] = layouts
        evidence[version]["trial"] = trial_state(snapshots[version], raw)
        evidence[version]["detours"] = detour_state(snapshots[version], raw)
        evidence[version]["detour_city"] = detour_city(city, snapshots[version])
        evidence[version].update(city_state(records, get, version, snapshots[version], raw, outside, city))
        evidence[version]["store_history"] = store_history(records, get, version, snapshots[version], raw,
                                                           evidence[version])
        evidence[version].update(level_history(records, get, version, ref, snapshots[version], raw))
        quests = {k: r for k, r in snapshots[version].items() if k in keys}
        for row in quests.values():
            for expression in row[6:8]:
                for key in condition_ids(expression):
                    if conditions.setdefault(key, raw[key]) != raw[key]:
                        raise ValueError(f"历史条件的定义发生变化 {version}/{key}")
        # City tables now also cover releases without a localized text sample.
        if text is None:
            if quests != snapshots[latest]:
                raise ValueError(f"需要为 {version} 增补主城与条件配置")
            sources[version] = latest
            continue
        latest = sources[version] = version
        shared, tasks, titles, objectives, related, catalog, chats = details(
            get, city, version, keys, snapshots[version], text)
        evidence[version]["mission_names"] = {
            key: text[row["name_key"]].strip() for key, row in evidence[version]["level_missions"].items()
        }
        evidence[version]["city_text"] = city_text(records, get, text, evidence[version], shared)
        evidence[version]["store_details"] = store_details(records, get, version, text, evidence[version])
        evidence[version]["guide_word_changes"] = guide_words(records, get, text, ui, guide_scripts)
        evidence[version]["guide_extra"] = historical_tips(records, get, text, layouts, guide_scripts)
        snapshots[version] = quests

        journey_titles = {node["title"]: text[node["title"]] for node in evidence[version].get("journey", {}).values()
                          if node["node"]}
        guides, messages, rules = references(get, version, tasks, raw)
        for dest, changes in ((identity, shared), (conditions, rules)):
            for key, value in changes.items():
                if dest.setdefault(key, value) != value:
                    raise ValueError(f"跨版本常量发生变化 {version}/{key}")
        playback = historical_playback(get, city, version, shared, text, scripts, outside, catalog)
        data[version] = dict(tasks=tasks, guides=guides, messages=messages, titles=titles,
                             periods=time_controls(records, get, text),
                             threads=message_scripts(records, get, text, version),
                             objectives=objectives, journey_titles=journey_titles, related=related,
                             catalog=catalog, visit_chats=chats, **playback)
    baseline = data[BASELINE]
    if keys != set(baseline["tasks"]):
        raise ValueError("对照任务范围不全")
    anchor = digest([
        [k, *identity[k], *baseline["tasks"][k][:4], baseline["titles"][k]]
        for k in sorted(keys)
    ])
    previous, changes = {}, {}
    for version, state in data.items():
        state["titles"] = {k: title for k, title in state["titles"].items() if title != baseline["titles"][k]}
        changes[version] = {section: diff for section, values in state.items()
                            if (diff := delta(previous.get(section, {}), values))}
        previous = state
    return dict(sources=digest(refs), reviewed=digest(scripts), guides=digest(guide_scripts),
                rescue_catalog_sha256=digest(rescue), city_catalog_sha256=digest(client),
                visit_shop_sha256=digest(shop),
                signature=anchor, boundary=sorted(boundary),
                quest_equivalence=sources, conditions=dict(sorted(conditions.items())),
                reader_history=reader_variants(consumers), unresolved_conditions=unresolved,
                state_checks=grouped_states(evidence), changes=changes)


def render(data):
    """One changed row per line to make configuration changes reviewable."""
    def compact(value, level):
        if not isinstance(value, dict) or not value:
            return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        body = ",\n".join(
            "  " * (level + 1) + json.dumps(str(key)) + ": " + compact(row, level + 1)
            for key, row in value.items()
        )
        return "{\n" + body + "\n" + "  " * level + "}"
    return compact(data, 0) + "\n"


def outside_steps(reading):
    with (reading / "season-branches.jsonl").open(encoding="utf-8") as stream:
        outside = [key for line in stream for key in json.loads(line)["steps"]]
    if len(outside) != 167 or len(set(outside)) != len(outside):
        raise ValueError("第一季路线外任务数量不符或编号重复")
    return set(outside)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path("build/phase3/branch-state/sources"))
    parser.add_argument("--reading", type=Path, default=Path("build/season1-city"))
    parser.add_argument("--output", type=Path, default=DATA / "history.json")
    parser.add_argument("--download", action="store_true", help="Download missing, hash-pinned source files")
    parser.add_argument("--check", action="store_true", help="Compare with the projection without rewriting it")
    args = parser.parse_args()
    outside = outside_steps(args.reading)
    output = render(project(args.cache, outside, download=args.download))
    if args.check:
        if args.output.read_text(encoding="utf-8") != output:
            raise ValueError(f"历史任务对照与源表不符 {args.output}")
    else:
        args.output.write_text(output, encoding="utf-8", newline="\n")
    print(f"已核验 {len(outside)} 个路线外任务，历史对照 {args.output}")


if __name__ == "__main__":
    main()
