"""Check the two city sequences bordering the tower investigation against the original tables."""

from __future__ import annotations

from scripts.branch_assets import SIDES, token_for
from scripts.branch_consumers import matches_terms
from scripts.branch_history import BASELINE, digest
from scripts.branch_older import required_lines
from scripts.branch_state_checks import _versions, object_checks
from scripts.branch_state_history import CHAPTER3_GOALS, state_reads
from scripts.branch_tower import investigation
from zzz_story.playback.city_goals import window_comparison
from zzz_story.playback.city_route import require
from zzz_story.playback.city_view import city_groups
from zzz_story.playback.voice import reading

# The archive has no slot for the welcome at the shop or the in-level encounters.
_REPLAYS = {
    10020304: (12210301, 1140140077, (10300010, 2030001, 10300020)),
    10020305: (12210302, 1140140078, (5030001, 10300030, 5030002, 10300040)),
    10020327: (12210312, 1140140088, (10300190, 10300200, 10300210, 2030006)),
}
_VISIT = [10020324, 10020325, 10020326, 10020327]
_WELCOME = (30300033, 30310033)
_LEVEL = (30380007, 30380008, 30380009)
CHAPTER3_MEDIA = (*_WELCOME, *_LEVEL, *(n for _, _, sequence in _REPLAYS.values() for n in sequence))


def _objectives(index, quests, snapshots):
    result = {}
    for key in CHAPTER3_GOALS:
        step, quest = index.steps[key], quests[key]
        cfg = snapshots[BASELINE]["catalog"][key]
        require(all(s["catalog"][key] == cfg for s in snapshots.values())
                and cfg["label"] == step["city_path"]["label_key"] and cfg["parent"] == step["parent"]
                and cfg["targets"] == step["city_targets"]
                and all(cfg[f] == digest(quest[f].strip()) for f in ("description", "target")),
                f"第三章任务说明、目标或对象不同 {key}")
        objects = []
        if cfg["targets"]:
            fields, objects = object_checks(index, key, step["city_objective"], snapshots, catalog=True)
            require([obj["tag"] for obj in objects] == cfg["targets"] and fields["versions"] == list(snapshots)
                    and all(o["versions"] == list(snapshots) for o in objects), f"第三章主城对象或交互有变 {key}")
        result[key] = dict(parent=cfg["parent"], objects=objects, missions=cfg["missions"], mentioned=cfg["mentioned"],
                           versions=list(snapshots), trigger_verified=False)
    return result


def _history(index, quests, source):
    """Compare paths in all 19 QuestConfig samples, including those without a city table."""
    groups = source["state_checks"]["chapter3"]
    baseline = _versions(groups, "第三章任务", list(source["snapshots"]))
    for raw, cfg in baseline.items():
        step, quest = index.steps[int(raw)], quests[int(raw)]
        gates = {int(k): rule for k, rule in cfg["gates"].items()}
        require(all(step["city_path"][f] == quest[f] == cfg[f] for f in ("previous", "next"))
                and all(matches_terms(step[f], cfg[f], gates) for f in ("activation", "completion")),
                f"第三章任务连接或条件与历史基线不同 {raw}")
    variants = []
    for group in groups:
        rows = group["data"]
        opening = rows["10020304"]
        ids = opening["previous"]
        require(ids in ([4025210], [4025210, 4025212]) and set(map(int, rows)) == set(CHAPTER3_GOALS) | set(ids)
                and all(rows[str(k)] == baseline[str(k)] for k in CHAPTER3_GOALS if k != 10020304)
                and opening == dict(baseline["10020304"], previous=ids), "第三章任务路径发生变化")
        sources = []
        for key in ids:
            row = rows[str(key)]
            expr = row["completion"]
            gate = row["gates"].get(expr)
            require(row["previous"] == ([4025209] if key == 4025210 else []) and row["next"] == [10020304]
                    and not row["activation"] and gate and len(gate) == 4 and gate == [3007, "", gate[2], 2]
                    and type(gate[2]) is int and gate[2] > 0, "看电视之前的等级条件或后继不同")
            sources.append(dict(step=key, condition=int(expr), level=gate[2]))
        variants.append(dict(versions=group["versions"], sources=sources, source_order_verified=False,
                             trigger_verified=False))
    require([(r["versions"][0], [s["level"] for s in r["sources"]]) for r in variants]
            == [("1.1", [34]), ("1.4", [30]), ("2.5", [1, 1])], "看电视之前的等级版本变化")
    return variants


def _route(chapters, key):
    matches = [r for r in chapters["Chapter03"] if key in r["steps"]]
    require(len(matches) == 1, f"第三章顺读位置不唯一 {key}")
    row = matches[0]
    steps = _VISIT if key == 10020327 else [key]
    require(row["steps"] == [t["step"] for t in row["tasks"]] == steps and row["step"] == steps[0],
            f"第三章任务窗口不完整 {key}")
    for a, b in zip(row["tasks"], row["tasks"][1:]):
        require(a["city_path"]["next"] == [b["step"]] and b["city_path"]["previous"] == [a["step"]]
                and a["parent"] == b["parent"], "第三章任务窗口内有断点、分叉或汇合")
    return row


def _replay(index, route, key, groups, resources):
    episode, condition, numbers = _REPLAYS[key]
    catalog = index.episodes[episode]
    scenes = [s for block in route["blocks"] for s in block["scenes"] if "replay" in s["facts"]]
    require([s["media"] for s in scenes] == list(map(token_for, numbers))
            and len(catalog["entries"]) == len(scenes), f"第三章回放顺序发生变化 {key}")
    versions = []
    for group in groups:
        cfg = group["data"][str(episode)]
        require(cfg["tape"] == catalog["tape_id"] and cfg["expression"] == str(condition)
                and cfg["checks"] == [[condition, key, 3]]
                and cfg["entries"] == [[e["archive_id"], n] for e, n in zip(catalog["entries"], numbers, strict=True)],
                f"第三章历史回放门槛或条目顺序发生变化 {episode}")
        versions.extend(group["versions"])
    entries = []
    for pos, scene in enumerate(scenes):
        token = scene["media"]
        fact = scene["facts"]["replay"]
        item, record = index.media[token], resources[token]
        require(fact["episode"] == episode and fact["position"] == pos and fact["replay_gate"] == key
                and fact["entry"] == catalog["entries"][pos] and fact["entry"]["media"] == token,
                f"第三章回放条目与登记不符 {episode}/{pos}")
        entry = dict(position=pos, media=token, archive=fact["entry"]["archive_id"], kind=item["kind"],
                     title=fact["entry"]["name"], lines=len(item["lines"]),
                     matching_samples=record["matching_registration_and_text"])
        if item["kind"] == "Comic":
            marks = record["comic"]
            entry["comic"] = dict(timeline=marks["name"], marker_count=len(marks["markers"]), markers=marks["markers"])
        entries.append(entry)
    edges = []
    for task in route["tasks"]:
        step = index.steps[task["step"]]
        require(all(task[k] == step[k] for k in ("city_path", "activation", "completion", "parent"))
                and not task["city_scripts"] and not step["city_events"], "第三章任务条件或主城脚本发生变化")
        edges.append(dict(step=task["step"], previous=step["city_path"]["previous"], next=step["city_path"]["next"],
                          activation=step["activation"]["expression"], completion=step["completion"]["expression"],
                          runtime_status_write_verified=False))
    return dict(
        task=key, episode=episode, name=catalog["name"], route_position=route["position"], entries=entries,
        route_steps=route["steps"], route_edges=edges,
        route_transition=dict(previous=edges[0]["previous"], next=edges[-1]["next"],
                              source="city_path", runtime_status_write_verified=False),
        replay_gate=key, condition=condition, versions=versions, scope="replay_catalog",
        order_verified=True, trigger_verified=False, playback_call_verified=False,
    )


def _independent_audio(row, replay):
    """Both fields are populated by the city-task exporter from the current quest index."""
    overlap = row.get("text_overlap")
    window = row.get("window")
    require(overlap == dict(relation="text_overlap", steps=replay["route_steps"][-2:],
                            episode=replay["episode"], condition=replay["condition"])
            and overlap["steps"] == [10020326, replay["replay_gate"]], "独立音频提示与主线回放的文字重叠关系有变")
    require(row["step"] == 10020332
            and window == dict(after=10020400, active=4030102, activation=1040140380, completion=1040140381)
            and row["parent"] == 40305 and not row["city_path"]["previous"] and not row["city_path"]["next"]
            and not row["city_scripts"], "独立音频提示的状态窗口或主城调用发生变化")
    return dict(task=row["step"], main_steps=overlap["steps"], episode=overlap["episode"],
                replay_gate=replay["replay_gate"], unlock_condition=overlap["condition"], window=window,
                trigger_verified=False, state_write_verified=False, repeated_playback_verified=False)


def _opening(index, source, snapshots, variants, goals):
    gate, = [r for r in source["parent_reads"] if r["reader"] == 10020305]
    step, following = goals[10020304], goals[10020305]
    require(gate["parent"] == step["parent"] == 40252 and gate["phase"] == "activation" and gate["state"] == 3
            and not index.steps[10020304]["city_path"]["next"] and not index.steps[10020305]["city_path"]["previous"]
            and following["parent"] == 100303000 and step["mentioned"] == 10010302 and not step["missions"]
            and following["missions"] == [step["mentioned"]]
            and index.steps[10020305]["legacy"] == [dict(mission=10010302, condition=1040140048, listed=True)],
            "看电视和调查委托的跨章衔接变化")
    for group in source["state_checks"]["chapter3"]:
        row = group["data"]["10020305"]
        rules = {int(k): v for k, v in row["gates"].items()}
        require(state_reads(row["activation"], rules) == [[gate["condition"], gate["parent"], 3]]
                and state_reads(row["completion"], rules) == [[1040140048, step["mentioned"], 3]],
                "调查委托的任务开启或完成条件有变")
    paper, = [r for r in source["news_pairs"] if r["id"] == 2000008]
    for sample in paper["variants"]:
        for version in sample["versions"]:
            group, = [row for row in variants if version in row["versions"]]
            first = [1120100021, 4025210, 1] if len(group["sources"]) == 1 else [1040140351, 10020304, 3]
            require(sample["first"] == first and sample["second"] == [1120100022, 10020305, 1],
                    "芭莱大厦报刊的进度读取消失或改变")
    require(all(s["tasks"][10020304][5] == step["mentioned"] for s in snapshots.values())
            and [o["tag"] for o in step["objects"]] == [203048, 203049]
            and len({o["position"] for o in step["objects"]}) == 1, "幕间看电视的两个主角目标或关联委托不符")
    return dict(variants=variants, newspaper=paper["id"], parent_condition=gate["condition"], parent=gate["parent"],
                mission=step["mentioned"], completion=1040140048, direct_path=False,
                runtime_status_write_verified=False, trigger_verified=False)


def _welcome(index, route, goals, snapshots):
    first, alias = map(token_for, _WELCOME)
    sequence = [s for b in route["blocks"] for s in b["scenes"]]
    require([s["media"] for s in sequence] == list(map(token_for, (10300190, 10300200, 30300033, 10300210, 2030006))),
            "回店交谈不在芮恩告别和数据读取之间")
    city = sequence[2]["facts"]["city"]
    require(city["context_only"] and city["steps"] == [10020326]
            and city["targets"] == [dict(step=10020326, matched_targets=[203032], other_objects=[])],
            "回店交谈的目标或证据范围改变")
    groups, aliases = city_groups(index, [10020326])
    require(list(groups) == [first] and aliases[first] == [alias], "回店交谈不再共用脚本和原文")
    (_, (action,)), = groups[first]
    rain, = goals[10020325]["objects"]
    koleda, = goals[10020326]["objects"]
    require(rain["tag"] == 203034 and action["action"] == "paired_cast"
            and action["value"] == koleda["tag"] == 203032 and action["position"] == koleda["position"]
            and action["second"] == 203033 and action["bound_side"] == "M"
            and [r["name"] for r in action["roles"]] == ["珂蕾妲", "格莉丝"]
            and all([(a["id"], a["name"]) for a in obj["interactions"]] == [(20000002, "交谈")]
                    for obj in (rain, koleda)), "街角或工作室角色和交互不符")
    grace = snapshots[BASELINE]["actors"][action["second"]]
    require(all(s["actors"][action["second"]] == grace for s in snapshots.values())
            and grace[1] == "Workshop_NPCPos_Grace_Chapter3_1", "格莉丝的工作室站位有变")
    return dict(step=10020326, media=first, aliases=[alias], after=sequence[1]["media"], before=sequence[3]["media"],
                target=koleda["tag"], supporting_object=action["second"], bound_side=action["bound_side"],
                scope="scene_context", trigger_verified=False, order_verified=False)


def _dialogue(index, routes, resources):
    points = {
        10300010: [(1, None, ("电视", "录像")), (-2, None, ("丽都频道",))],
        10300020: [(11, "妮可", ("芮恩", "存储单元")), (-1, "安比", ("芭莱大厦", "会合"))],
        10300190: [(-1, None, ("芮恩", "珂蕾妲", "格莉丝"))],
        10300200: [(0, "芮恩", ("两位店长",)), (-1, None, ("珂蕾妲", "回去"))],
        30300033: [(0, "珂蕾妲", ("绳匠",)), (1, "格莉丝", ("好久不见",)),
                   (2, None, ("快进来", "存储单元", "拿到手"))],
        10300210: [(0, "珂蕾妲", ("存储单元",)), (13, "Fairy", ("音频数据", "旧都陷落前夕")),
                   (-1, "Fairy", ("肯定",))],
    }
    result = {token_for(n): required_lines(index, n, routes, picks) for n, picks in points.items()}
    for number, terms in ((2030001, ("远景爆破案",)), (2030006, ("播放就交给你", "正在载入音频"))):
        token = token_for(number)
        markers = resources[token]["comic"]["markers"]
        for side in SIDES:
            lines = reading(index.media[token], routes[side], side)
            require(len(markers) == len(lines) and all(word in lines[i]["text"] for i, word in enumerate(terms)),
                    "第三章漫画开场与前一段交谈不符")
        result[token] = dict(opening_markers=markers[:len(terms)])
    return result


def attach_chapter3(index, quests, source, outside, snapshots, chapters, routes, resources, levels):
    variants = _history(index, quests, source)
    require("30级" in quests[4025210]["target"] and all(
        ("34级" if v in ("1.1", "1.3") else "30级") in s["titles"].get(4025210, quests[4025210]["target"])
        for v, s in snapshots.items()
    ), "看电视之前的任务目标文字有变")
    goals = _objectives(index, quests, snapshots)
    rows = {key: _route(chapters, key) for key in _REPLAYS}
    replays = {key: _replay(index, route, key, source["state_checks"]["replays"], resources)
               for key, route in rows.items()}
    audio = outside[10020332]
    require(window_comparison(index, quests, 10020332) == audio.get("text_overlap")
            and audio.get("window") == index.steps[10020332].get("city_window"), "独立音频提示的任务来源不符")
    # Keep the two city replay records at their existing export location.
    source["assessment"]["chapter3_replays"] = [replays[10020304], replays[10020327]]
    source["chapter3"] = dict(
        objectives=goals, opening=_opening(index, source, snapshots, variants, goals),
        investigation=investigation(index, rows[10020305], replays[10020305], levels, snapshots, source),
        welcome=_welcome(index, rows[10020327], goals, snapshots), lines=_dialogue(index, routes, resources),
        independent_audio=_independent_audio(audio, replays[10020327]), trigger_verified=False,
    )
