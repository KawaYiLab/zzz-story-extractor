"""Cross-check distinct event predicates, dialogue paths and repeated objectives."""

from __future__ import annotations

from scripts.branch_assets import SIDES, token_for
from scripts.branch_city_history import FIRST, NIGHTS, SCHEDULE, SECOND
from scripts.branch_history import BASELINE, condition_ids, digest, linear_paths
from scripts.branch_older import _required_sequence
from scripts.branch_state_checks import _versions
from scripts.branch_state_history import state_reads
from zzz_story.playback.city_route import require
from zzz_story.playback.legacy_city import _reachable
from zzz_story.playback.voice import reading

DAILY = (30100103, 30100104)
SOFA = (30200025, 30200026, 30200027, 30200031)

# Compare a sibling's mandatory line with the *next* objective's reason for
# resting. The current target just says "go home" in four of the five cases.
_CHATS = {
    10020244: (30200002, 10020245, 5, ("收到尾款", "这个月就轻松多了")),
    10020246: (30200003, 10020247, 12, ("早日顺利完成委托", "尾款")),
    10020248: (30200010, 10020249, 13, ("享受", "相对悠闲的生活")),
    10020270: (30200014, 10020271, 13, ("妮可", "芮恩", "什么样的人")),
    10020272: (30200017, 10020234, 12, ("晚安",)),
}


def _samples(groups):
    return {v: block["data"] for block in groups for v in block["versions"]}


def _single(condition, step, state):
    code = condition["expression"]
    require(code.isdecimal() and condition["reads"] == [[int(code), step, state]]
            and condition["gates"] == {code: [3014, f"ID:{step}|State:{state}", 1, 2]},
            f"状态检查不再唯一指向 {step} 的状态 {state}")


def _check_condition(condition):
    """A missing field is distinct from an available but empty expression."""
    if condition is None:
        return
    raw = {int(k): value for k, value in condition["gates"].items()}
    expr = condition["expression"]
    require(isinstance(expr, str) and set(condition_ids(expr)) == set(raw)
            and state_reads(expr, raw) == condition["reads"], "主城历史条件或操作数不完整")


def _facts(source, tasks, snapshots):
    groups = source["state_checks"]
    versions = list(source["snapshots"])
    for name in ("world", "defaults", "time_events", "tutorials", "notices", "milestones", "newspapers", "city_text"):
        expected = versions
        if name == "city_text":
            expected = list(snapshots)
        elif name == "newspapers":
            expected = versions[:versions.index(BASELINE) + 1]
        _versions(groups[name], name, expected)
    for name in ("time_events", "newspapers", "defaults", "tutorials"):
        for block in groups[name]:
            entries = block["data"]
            if name == "time_events":
                entries = entries.get("entries")
            for reader, item in (entries or {}).items():
                for field in (("condition",) if name == "tutorials" else ("first", "second")):
                    cond = item[field]
                    _check_condition(cond)
                    if not cond:
                        continue
                    for number, step, state in cond["reads"]:
                        if step not in tasks or tasks[step]["boundary"]:
                            continue
                        rows = tasks[step]["playback"].setdefault("city_conditions", [])
                        row = dict(source=name, reader=int(reader), field=field, expression=cond["expression"],
                                   condition=number, state=state, trigger_verified=False)
                        prior = next((r for r in reversed(rows) if all(r[k] == v for k, v in row.items())), None)
                        if prior and versions.index(prior["versions"][-1]) + 1 == versions.index(block["versions"][0]):
                            prior["versions"].extend(block["versions"])
                        else:
                            rows.append(dict(**row, versions=list(block["versions"])))
    return {name: _samples(groups[name]) for name in (
        "world", "defaults", "time_events", "tutorials", "notices", "milestones", "newspapers", "city_text",
    )}


def _windows(source, tasks, events):
    before, changed, later = source["state_checks"]["time_events"]
    require(changed["versions"] == [BASELINE] and later["versions"][0] == "2.6"
            and later["data"]["fields"] is False, "时间事件的数值列或版本范围不同")
    early = before["data"]["entries"]
    require(set(later["data"]["ids"]) == set(map(int, early)), "新版时间事件丢失编号")
    by_start = {r["step"]: r for r in source["time_controls"]}
    require(set(by_start) == {row[2] for row in NIGHTS.values()}, "时间事件与凌晨路径范围不一致")
    for number, (previous, state, start, offset) in NIGHTS.items():
        old = early[str(number)]
        new = events[BASELINE]["entries"][str(number)]
        item = by_start[start]
        step = item["prefix"][offset]
        _single(old["first"], previous, state)
        _single(old["second"], step, 1 if offset == 1 else 3)
        require(old["first"] == new["first"] and old["value"] == new["value"]
                and new["second"]["gates"] == {"30070001": [3007, "", 1, 2]}
                and new["second"]["expression"] == "30070001", "时间事件的替换条件不同")
        item["event"] = dict(id=number, versions=before["versions"], first=previous, first_state=state,
                             second=step, second_state=old["second"]["reads"][0][2], offset=offset,
                             activation_order_verified=False, trigger_verified=False)
        if previous in tasks:
            tasks[previous]["playback"].setdefault("paired_nights", []).append(start)
    return by_start


def _current_events(index, source, events):
    """Compare both expressions and operand definitions. A shared ID alone is insufficient."""
    old = source["state_checks"]["time_events"][0]["data"]["entries"]
    baseline = events[BASELINE]["entries"]
    for number in (*SCHEDULE, 3001008, 3001009, 3001026, 3001027):
        row = old[str(number)]
        left, right, state = (10020221, 10020224, 1) if number in SCHEDULE else {
            3001026: (10021131, 10020224, 1), 3001027: (10021132, 10020282, 1),
        }.get(number, (10020135, 10020221, 3))
        _single(row["first"], left, 3)
        _single(row["second"], right, state)
        later = baseline[str(number)]
        if number in (3001026, 3001027):
            require(row["first"] == later["first"] and row["value"] == later["value"]
                    and later["second"]["gates"] == {"30070001": [3007, "", 1, 2]},
                    "休息或委托后的时间条件变化不符")
        else:
            require(row == later, "查看日程的时间条件变化")
    data = index.diagnostics.get("season_conditions", {})
    if not data.get("time_events"):
        return
    operands = {str(t["id"]): [t[k] for k in ("kind", "arguments", "value", "mode")] for t in data["operands"]}
    matches = {}
    for event in data["time_events"]:
        key = event["id"]
        row = baseline.get(str(key))
        if not row or row["value"] != event["value"]:
            continue
        expected = {s: row[name]["expression"] for s, name in ((2, "first"), (10, "second")) if row[name]["expression"]}
        if (expected == {c["slot"]: c["rule"]["expression"] for c in event["checks"]}
                and all(operands.get(k) == v for name in ("first", "second") for k, v in row[name]["gates"].items())):
            matches[key] = event["pools"]
    source["current_time_events"] = dict(baseline=BASELINE, matches=matches, trigger_verified=False)


def _scene(index, routes, number, side):
    item = index.media[token_for(number)]
    return item["dialogue"][item["assets"][side]], reading(item, routes[side], side)


def _original(locations, number):
    token = token_for(number)
    _, page, anchor, record = locations[token]
    require(record["media"] == token and record["sequence_status"] == "unplaced", "未定位对白的归属变化")
    return dict(media=token, page=page, anchor=anchor, trigger_verified=False)


def _evenings(index, quests, tasks, outside, nights, routes, snapshots):
    for key, (number, after, pos, clues) in _CHATS.items():
        prefix, = [p for p in nights.values() if p["prefix"][1:] == [key, after]]
        require(outside[after]["city_targets"] == [1007] and all(
            s["tasks"][key][1] == [after] and s["tasks"][after][0] == [key]
            and s["descriptions"][after] == digest(" ".join(quests[after]["description"].split()))
            for s in snapshots.values()
        ), "夜间交谈后不是同一份休息说明")
        require(all(word in quests[after]["description"] for word in clues), "休息说明缺少对白中的线索")
        match = dict(media=token_for(number), start=prefix["step"], chat=key, rest=after,
                     phrases=list(clues), routes={}, trigger_verified=False)
        for side in SIDES:
            proof, lines = _scene(index, routes, number, side)
            name = "哲" if side == "F" else "铃"
            actor, = [a for a in outside[key]["objects"] if a["name"] == name]
            required = (lines[0], lines[pos], lines[-1])
            require(all(word in lines[pos]["text"] for word in clues)
                    and lines[pos]["speaker"] == lines[0]["speaker"] == name and "晚安" in lines[-1]["text"],
                    "晚安前的台词、说话人或休息说明发生变化")
            match["routes"][side] = dict(
                name=name, target=actor["tag"], context=lines[pos]["source_key"],
                required=_required_sequence(proof, side, tuple(r["_address"] for r in required)),
            )
        tasks[key]["playback"]["evening"] = match
        tasks[after]["playback"]["rest_after"] = dict(step=key, media=match["media"], trigger_verified=False)
        prefix["chat"] = number


def _unplaced(index, tasks, outside, source, routes, locations, resources, snapshots):
    comparisons = source["sofa_comparisons"] = []
    for n in SOFA:
        resource = resources[token_for(n)]
        row = _original(locations, n)
        for side in SIDES:
            effect = resource["effects"][side]
            jump = effect["transition"]
            require(effect["conditional"] and effect["local_variable"] == "TimeGroup"
                    and [w["value"] for w in effect["branches"]] == [1, 0]
                    and all(s["transitions"][jump][:2] == [False, "Workshop_PlayerPos_Pos2"] for s in snapshots.values()),
                    "沙发选项已出现指定落点或写入条件变化")
            require(row.setdefault("transition", jump) == jump, "两条视角的沙发转场不同")
        comparisons.append(row)
    source["daily_comparisons"] = [_original(locations, n) for n in DAILY]
    for key in (10020167, 10020168):
        require(outside[key]["city_targets"] == [100901] and all(
            s["tasks"][key][:4] == [[], [], "", ""] and s["transitions"][10140][:2] ==
            [True, "Workshop_PlayerPos_Quest10020167"] for s in snapshots.values()
        ), "家庭活动日程的独立入口或落点变化")
    for side in SIDES:
        for n in DAILY:
            _, lines = _scene(index, routes, n, side)
            require("家庭活动日程" in lines[0]["text"] and lines[0]["speaker"] == ("哲" if side == "F" else "铃"),
                    "家庭活动日程的对白或视角变化")
        brief, = _scene(index, routes, 30200018, side)[1]
        require("晚安" in brief["text"] and brief["speaker"] == ("哲" if side == "F" else "铃"), "晚安提醒有变化")
    tasks[10020167]["playback"]["daily_alternative"] = 10020168
    tasks[10020168]["playback"]["daily_alternative"] = 10020167


def _commission_dialogues(index, routes, tasks, snapshots, resources):
    shop = tasks[10020045]["playback"]["store_comparison"] = dict(routes={}, trigger_verified=False)
    roland = tasks[10020185]["playback"]["patrol_comparison"] = dict(routes={}, trigger_verified=False)
    for side in SIDES:
        a, first = _scene(index, routes, 30100119, side)
        b, second = _scene(index, routes, 30200012, side)
        require(first[0]["speaker"] == second[0]["speaker"] == "恩佐" and "模拟" in first[0]["text"]
                and "伊埃斯" in second[0]["text"] and all("改装功能" in r["text"] for r in (first[18], second[21]))
                and resources["perform:30100119"]["effects"][side]["transition"] == 1025
                and all(s["transitions"][1025] == [False, ""] for s in snapshots.values()), "恩佐的两种开场不符")
        common = [[row["source_key"], other["source_key"]] for row, other in zip(first[1:20], second[4:23], strict=True)
                  if row["text"] == other["text"] and row.get("speaker") == other.get("speaker")]
        require(len(common) == 16, "恩佐邀约相同台词数量不符")
        shop["routes"][side] = dict(
            shared=common, first=_required_sequence(a, side, tuple(first[i]["_address"] for i in (0, 18, 19))),
            second=_required_sequence(b, side, tuple(second[i]["_address"] for i in (0, 21, 22))),
        )
        talk, rows = _scene(index, routes, 30100190, side)
        follow, later = _scene(index, routes, 30100191, side)
        wrong, other = _scene(index, routes, 30100097, side)
        require(rows[0]["speaker"] == "罗兰" and "明天" in rows[5]["text"] and "奥菲莉亚" in rows[5]["text"]
                and "埃珐" in rows[11]["text"] and "今天" in later[0]["text"] and "奥菲莉亚" in later[1]["text"]
                and other[0]["speaker"] == "柏莎"
                and ("position", "FortuneHIA_PlayerPos_Quest10020185") in _reachable(wrong, side)[1],
                "罗兰提到的次日安排或协会同编号站位不符")
        roland["routes"][side] = dict(
            today=_required_sequence(talk, side, tuple(rows[i]["_address"] for i in (0, 5, 11))),
            next_day=_required_sequence(follow, side, tuple(row["_address"] for row in later)), speaker_conflict="柏莎",
        )


def _path(rows, path):
    for left, right in zip(path, path[1:]):
        require(rows[left][1] == [right] and rows[right][0] == [left], f"任务顺序不再唯一 {left}/{right}")


def _night_paths(index, outside, source, snapshots, nights):
    """Group same-parent fragments by shared event checks. No inferred
    links are exported as quest successors, calls or confirmed chronology.
    """
    sequences = {}
    for v, state in snapshots.items():
        if v == BASELINE:
            continue
        paths = list(linear_paths(state["tasks"], set(outside), index.steps))
        owner = {k: path[0] for path in paths for k in path}
        fragments = {p[0]: p for p in paths}
        source_of, next_event = {}, {}
        for start, item in nights.items():
            e = item["event"]
            first = e["first"]
            require(owner[start] == start and fragments[start][:3] == item["prefix"]
                    and index.steps[first]["parent"] == index.steps[start]["parent"], "时间事件引用的任务段不符")
            if first not in owner:
                require(first == 10020147 and first in index.steps, "时间事件缺少章节内的参考目标")
                continue
            previous = owner[first]
            require(previous != start and previous not in next_event and start not in source_of,
                    "同一任务段遇到多个时间事件入口或出口")
            source_of[start], next_event[previous] = previous, start
        seen = set()
        for root in next_event.keys() - source_of.keys():
            track = [root]
            while track[-1] in next_event:
                require(track[-1] not in seen, "时间事件对照成环")
                seen.add(track[-1])
                track.append(next_event[track[-1]])
            key = (index.steps[root]["parent"], tuple(track))
            sequences.setdefault(key, []).append(dict(version=v, fragments=[fragments[k] for k in track]))
        require(seen == set(next_event), "时间事件对照中出现了单独的环")
    result = []
    for (parent, track), variants in sorted(sequences.items()):
        require([v["version"] for v in variants] == list(snapshots)[:-1], "各版本的时间事件配对不同")
        rows = []
        for v in variants:
            if rows and rows[-1]["fragments"] == v["fragments"]:
                rows[-1]["versions"].append(v["version"])
            else:
                rows.append(dict(versions=[v["version"]], fragments=v["fragments"]))
        result.append(dict(parent=parent, starts=list(track), variants=rows, order_verified=False,
                           events=[nights[k]["event"]["id"] for k in track[1:]], trigger_verified=False))
    require(len(result) == 3 and sum(len(x["events"]) for x in result) == 7, "夜间任务对照范围不完整")
    source["night_paths"] = result


def _entries(index, quests, tasks, source, snapshots, samples, rules):
    old_versions = list(snapshots)[:-1]
    paths = source["changed_entries"] = []
    # The first four share exactly one condition between the object's first
    # field and the tutorial. VR has a different, message-based prerequisite.
    for old, fresh, follow, tag, group, level in (
        (10020045, 10021182, [10020073, 10020102], 1011, 8, None),
        (10020190, 10021189, [10020191], 102302, 71, 21),
        (10020186, 10021190, [10020187], 1003, 53, 21),
        (10020237, 10021191, [10020242, 10021133], 102102, 73, 25),
        (10021162, 10021186, [10021163, 10021164], None, 72, None),
    ):
        current = index.steps[fresh]
        require(current["parent"] == index.steps[old]["parent"] and not current.get("city_targets")
                and current["city_path"]["label_key"] == index.steps[old]["city_path"]["label_key"]
                and all(quests[old][f] == quests[fresh][f] for f in ("target", "description")),
                "相同目标的两份入口不再同名或对象变化")
        end = follow[0] if group == 8 else follow[-1]
        if tag:
            require(index.steps[end]["city_targets"] == [tag], "页面引导的目标已更换")
        for v, state in snapshots.items():
            rows = state["tasks"]
            if v == BASELINE:
                _path(rows, [fresh, *follow])
                require(not rows[fresh][0] and not rows[old][1] and rows[end][3] == "30070001"
                        and state["descriptions"][old] == state["descriptions"][fresh], "新版替代入口不符")
            else:
                _path(rows, [old, *follow])
                term = rules[int(rows[end][3])]
                require(fresh not in rows and term["kind"] == 3080 and term["arguments"] == f"GroupID:{group}",
                        "旧版任务不再检查引导")
        gate = None
        for v, defaults in samples["defaults"].items():
            tutorial = samples["tutorials"][v][str(group)]
            if defaults is None:
                require(tutorial["condition"] is None, "较新引导仍含旧条件")
                continue
            cond = tutorial["condition"]
            if tag:
                obj = defaults[str(tag)]
                require(obj["first"] == cond, "默认对象与引导条件不同")
                if group in (71, 73):
                    require(obj["second"] == cond and obj["actions"] == [15001108 if group == 71 else 15001109],
                            "罗兰或奥菲莉亚的交谈配置变化")
            if v == BASELINE:
                gate = cond
                if tag:
                    expected = "1040140212" + (f"&300700{level}" if level else "")
                    require(cond["expression"] == expected and cond["reads"] == [[1040140212, 19900101, 3]]
                            and (not level or cond["gates"][f"300700{level}"] == [3007, "", level, 2]),
                            "新版对象或引导入口的声望和等级条件变化")
                else:
                    _single(cond, 10021159, 3)
            else:
                _single(cond, old, 3)
        record = dict(original=old, replacement=fresh, following=follow, target=tag, guide=group, required_at=end,
                      original_samples=old_versions, new_gate=gate, level=level, trigger_verified=False)
        paths.append(record)
        for key in (old, fresh, *follow):
            if not tasks[key]["boundary"]:
                tasks[key]["playback"]["changed_entry"] = fresh
    for v, state in snapshots.items():
        rows = state["tasks"]
        _path(rows, [10021139, 10021140, 10021141])
        _path(rows, [10021111, 10021112, 10021123, 10021113, 10021114])
        require(rows[10020102][3] == ("30070001" if v == BASELINE else "1091170009")
                and rows[10021140][3] == "30120042", "改装店或作战桌条件有变化")
        first_exam = v in ("1.1", "1.3")
        require(rows[10021112][3] == ("1071040040" if first_exam else "30070001")
                and rows[10021123][3] == ("1130100018" if first_exam else "30070001")
                and state["guides"][30] == ["1071040040", "AbyssEntrancePage"], "考核后查看酬劳的引导发生变化")
        require(all(samples["city_text"][v]["actions"][str(n)][1] == "交谈" for n in (15001108, 15001109)),
                "哨站默认交互文字变化")
        if 10021200 in rows:
            _path(rows, [10021200, 10021201, 10021202])
    for version, defaults in samples["defaults"].items():
        if defaults is None:
            continue
        guides = samples["tutorials"][version]
        terminal = defaults["102101"]["first"]
        table = defaults["102201"]["first"]
        require(terminal == guides["28"]["condition"], "作战电脑与引导条件不符")
        if version == BASELINE:
            require(terminal["expression"] == "1040140114|1040140964" and table["expression"] == "1040141005|1040140215"
                    and terminal["reads"] == [[1040140114, 10021111, 3], [1040140964, 225040105, 3]]
                    and table["reads"] == [[1040141005, 225050104, 3], [1040140215, 10021139, 3]],
                    "新版哨站的任选条件不符")
        else:
            _single(terminal, 10021111, 3)
            _single(table, 10021139, 3)


def _milestones(source, tasks, index, snapshots, outside, samples):
    early, late = source["state_checks"]["milestones"]
    require(late["data"] is None and late["versions"][0] == "2.6", "平台清单版本范围变化")
    result = source["platform_lists"] = []
    for raw, record in early["data"].items():
        items = record["steps"]
        conflicts = {}
        for v, state in snapshots.items():
            for path in linear_paths(state["tasks"], set(outside), index.steps):
                shared = [key for key in path if key in items]
                for first, second in zip(shared, shared[1:]):
                    if items.index(first) > items.index(second):
                        conflicts.setdefault((first, second), []).append(v)
        result.append(dict(id=int(raw), name=samples["city_text"][BASELINE]["milestones"][raw], steps=items,
                           conflicts=[dict(path=list(pair), versions=versions) for pair, versions in conflicts.items()],
                           trigger_verified=False, order_verified=False))
        for pos, key in enumerate(items):
            if key in outside:
                tasks[key]["playback"]["platform_reference"] = dict(group=int(raw), ordinal=pos, order_verified=False)
    require(any(row["path"] == [10020142, 10020073] for row in result[0]["conflicts"]),
            "平台清单与实际任务路径的反例缺失")


def _rank(source, tasks, snapshots, samples):
    changes = source["state_checks"]["world"]
    require([b["versions"][0] for b in changes] == ["1.1", "1.4", "2.0", "2.5", "3.1"], "晋升表版本范围变化")
    for v, group in samples["world"].items():
        first, second = group["ranks"]
        require(first["level"] == 20 and second["level"] == 30 and first["mission"] == 19900101
                and second["mission"] == 19900102, "声望试炼委托或等级变化")
        _single(first["activation"], 19900101, 2)
        _single(second["activation"], 19900102, 2)
        if v not in snapshots:
            continue
        rows = snapshots[v]["tasks"]
        for k in (*FIRST, *SECOND):
            require(group["steps"][str(k)]["expression"] == rows[k][3], "晋升等级与主城步骤不符")
        if v == BASELINE:
            require(first["listed"] == [10021183] and rows[10021183][0] == [10020155, 10020201]
                    and not rows[10021183][1] and not second["listed"], "新版声望提示的目标变化")
            _path(rows, [10021193, 10021192, 10021184, 10020243, 10021173, 10021174])
            require(rows[10021193][3] == "30070020" and rows[10021184][3] == "1130100010"
                    and not rows[10021174][1] and rows[10021185][1] == [10020280]
                    and rows[10020280][0] == [10020266, 10021185], "驱动盘入口或新晋升路径有变化")
        else:
            require(first["listed"] == rows[10020243][0] == [10020155, 10020201] and 10021183 not in rows,
                    "旧版晋升登记与前置不同")
            _path(rows, [10020243, 10021173, 10021174, 10020277])
        require(rows[10020243][3] == "1040140212" and rows[10021174][3] == "1130100009",
                "晋升与驱动盘的完成检查不符")
    source["rank_stages"] = []
    for block in changes:
        data = block["data"]
        a, b = data["ranks"]
        first, second = (data["steps"][str(keys[0])] for keys in (FIRST, SECOND))
        require(all(data["steps"][str(k)] == first for k in FIRST)
                and all(data["steps"][str(k)] == second for k in SECOND), "同组的声望检查发生分化")
        stage = dict(first=first, second=second, observations=[a["observations"], b["observations"]])
        previous = source["rank_stages"][-1] if source["rank_stages"] else None
        if previous and all(previous[k] == value for k, value in stage.items()):
            previous["versions"].extend(block["versions"])
        else:
            source["rank_stages"].append(dict(versions=list(block["versions"]), **stage))
    require(len(source["rank_stages"]) == 4, "旧版晋升要求的阶段有变化")
    trial = _samples(source["state_checks"]["trial"])
    for v in ("1.4", "1.5", "1.6", "1.7"):
        second = samples["world"][v]["ranks"][1]
        require(trial[v]["steps"][0]["gates"]["1181690002"] == [3169, "", second["observations"], 2]
                and second["observations"] == 90 and second["listed"] == [10010201],
                "第二次晋升的独立试炼与观测数据不符")
    for k in (*FIRST, *SECOND):
        tasks[k]["playback"]["rank_check"] = 1 if k in FIRST else 2


def _notice(source, samples, outside):
    for v, data in samples["notices"].items():
        _single(data["fairy"]["10008"][0]["condition"], 10020203, 1)
        new = tuple(map(int, v.split("."))) >= (2, 5)
        _single(data["fairy"]["10020"][0]["condition"], 225060102 if new else 10020179, 3)
        if not new:
            _single(data["anby"], 4025201, 1)
        elif v == BASELINE:
            require(data["anby"]["expression"] == "1040140318|1040141017"
                    and data["anby"]["reads"] == [[1040140318, 4025201, 1], [1040141017, 225070101, 1]],
                    "安比通信录的另一入口变化")
        else:
            require(data["anby"] is None, "新版通信录仍有旧条件")
    for row in outside[10020203].get("access_checks", ()):
        if row["source"] == "HollowFairyConfig":
            require(row["group"] == 10008 and row["state"] == 1 and all(
                text["fairy"][str(row["reader"])] == digest(row["body"]["text"])
                for text in samples["city_text"].values()), "建材委托的 Fairy 提示文字有变化")
    source["news_pairs"] = []
    for number, item in samples["newspapers"][BASELINE].items():
        heading = samples["city_text"][BASELINE]["newspapers"][number]
        require(all(t["newspapers"][number] == heading for t in samples["city_text"].values()), "报刊亭标题有变化")
        variants = []
        for version, rows in samples["newspapers"].items():
            row = rows[number]
            a, = row["first"]["reads"]
            b, = row["second"]["reads"]
            if variants and variants[-1]["first"] == a and variants[-1]["second"] == b:
                variants[-1]["versions"].append(version)
            else:
                variants.append(dict(versions=[version], first=a, second=b))
        source["news_pairs"].append(dict(id=int(number), heading=heading, variants=variants, trigger_verified=False))


def attach_city_checks(index, quests, tasks, source, outside, snapshots, rules, routes, locations, resources):
    samples = _facts(source, tasks, snapshots)
    nights = _windows(source, tasks, samples["time_events"])
    _current_events(index, source, samples["time_events"])
    _night_paths(index, outside, source, snapshots, nights)
    _evenings(index, quests, tasks, outside, nights, routes, snapshots)
    _unplaced(index, tasks, outside, source, routes, locations, resources, snapshots)
    _commission_dialogues(index, routes, tasks, snapshots, resources)
    _entries(index, quests, tasks, source, snapshots, samples, rules)
    _milestones(source, tasks, index, snapshots, outside, samples)
    _rank(source, tasks, snapshots, samples)
    _notice(source, samples, outside)
