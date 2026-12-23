"""A reviewed reading of Chapter070. No scene here becomes a synthetic graph call.

The scene selections are editorial. They remain usable only when the current
bundle reproduces the independent task, cast, branch and stage observations.
"""

from __future__ import annotations

import hashlib
import json

from ..story.routes import select_route
from .city_route import (
    all_paths,
    commission,
    decisions,
    placement,
    recording,
    require,
    runtime,
    scene,
    sibling_targets,
    state,
    track,
)
from .legacy import linked_battles
from .plan import chapter_plan
from .voice import reading

_WIKI = "https://zenless-zone-zero.fandom.com/wiki/"
_RECORDS = (
    "Is_This_the_End_or_the_Beginning%3F",
    "Sacrifices_%26_Exaltists",
    "Fate_Rises_and_Falls%2C_But_You_Are_the_Beacon",
    "Who_Will_Get_the_Sacrifice_Core",
    "Fate_is_Never_Biased",
    "The_Mockingbird%27s_Still_Alive",
    "Long-Lost_Harmony",
    "Those_With_Steadfast_Ambition",
    "Applause_for_the_Mockingbird",
    "The_Ending_She_Foresaw",
    "The_Song_for_Tomorrow",
)
SOURCES = {n: _WIKI + slug + "#Dialogue" for n, slug in enumerate(_RECORDS, 1)}
SOURCES[12] = "https://gamewith.jp/zenless/495095"
SOURCES[13] = _WIKI + "Leisurely_Lull%3A_Wandering_Visitor#Dialogue"
PLAY_LOG = "https://www.backyrd.net/entry/20250424/1745499310"

# Exact scope of the twelve reviewed cases. The order comes from the tracks.
_TARGETS = {
    4070101: (600701001, 600701002),
    4070125: (1007,),
    4070102: (600701003,),
    4070103: (600701007,),
    4070108: (600701017, 600701018),
    4070110: (600701019,),
    4070111: (600701043, 600701044),
    4070113: (600701025, 600701027, 600701028),
    4070210: (600702012,),
    4070118: (600701046, 600701047),
    4070120: (600701053, 600701054),
    4070307: (600703014, 600703015),
}
_SIBLINGS = {
    4070101: 807013001,
    4070108: 10700110,
    4070111: 807013012,
    4070118: 807013018,
    4070120: 807013021,
    4070307: 807033006,
}
_REVIEW = {
    4070101: (1,),
    4070125: (1,),
    4070102: (1,),
    4070103: (1,),
    4070108: (3, 4),
    4070110: (5,),
    4070111: (5, 6),
    4070113: (6,),
    4070210: (9,),
    4070118: (9, 10),
    4070120: (11,),
    4070307: (12, 13),
}
# Update only after rechecking both routes and the cited sequence when the
# dialogue changes. Unrelated client patches can keep the reviewed material.
_REVIEW_TEXT = "88365aedd830eb2697f0c01622d8487d06adf1591cf65f29a039c478d74fb961"
_GOALS = {
    4070101: "似乎有事情要说",
    4070125: "在沙发上休息",
    4070102: "莱卡恩就在录像店外",
    4070103: "询问薇薇安的意见",
    4070108: "回到录像店",
    4070110: "薇薇安的状态似乎不太好",
    4070111: "似乎有事情要说",
    4070113: "拍照发给薇薇安",
    4070210: "药效已经褪去",
    4070118: "似乎有事情要说",
    4070120: "还有很多事情存在疑问",
    4070307: "把仪玄的事情告诉",
}


def _path(index):
    plan = chapter_plan(index, "Chapter070")
    main = track(index, 4070101, 4070121)
    guest = track(index, 4070301, 4070307)
    port = track(index, 4070212, 4070211)
    handoffs = [(v["previous"], v["next"], v["requires"]) for v in plan.handoffs]
    require(
        main + guest + [4070401] in plan.tracks
        and port in plan.tracks
        and (4070121, 4070301, 40701) in handoffs
        and (4070307, 4070401, 40703) in handoffs
        and {4070206, 4070305}.issubset(plan.independent),
        "尾音主线和插曲的衔接不符",
    )
    gates = [
        dict(step=k, field=field, **state(index.steps[k], field, parent))
        for k, field, parent in (
            (4070101, "activation", 40655),
            (4070116, "completion", 40702),
            (4070301, "activation", 40701),
            (4070401, "activation", 40703),
        )
    ]
    resume = index.steps[4070116]["city_resume"]
    require(
        resume["target"] == 40702
        and resume["scope"] == "parent"
        and resume["condition"] == gates[1]["condition"]
        and port in resume["segments"]
        and [4070206] in resume["segments"]
        and (resume["previous"], resume["next"]) == (4070115, 4070117),
        "切换雨果视角的完成条件不符",
    )
    # This is a reading window. 4070116 only checks completion of 40702.
    at = main.index(4070116)
    order = main[: at + 1] + port + main[at + 1 :] + guest
    checkpoints = [
        v
        for v in index.diagnostics["city_objectives"]["checkpoints"]
        if v["id"] == 1011 and v["key"] == "Ps_Task_Name_1011"
    ]
    require(
        len(checkpoints) == 1
        and checkpoints[0]["steps"]
        == [
            4070103,
            4070122,
            4070107,
            4070110,
            4070113,
            4070201,
            4070209,
            4070211,
            4070121,
        ]
        and [k for k in order if k in checkpoints[0]["steps"]] == checkpoints[0]["steps"],
        "独立进度表与主线顺序冲突",
    )
    graphs = runtime(index, set(plan.keys(index)))
    bound = {g["task"] for g in graphs}
    require(
        bound == {k for k in plan.keys(index) if index.steps[k]["city_events"]} and bound.isdisjoint(_TARGETS),
        "主城运行图归属发生变化",
    )
    for key, media in ((4070107, "perform:807013010"), (4070306, "perform:10700420")):
        require(
            any(
                g["task"] == key
                and g["completion_matches"]
                and any(c["media"] == media and "exit" in c for c in g["calls"])
                for g in graphs
            ),
            "前序交互或退出回调不符",
        )
    return dict(
        order=order,
        checkpoints=checkpoints[0],
        gates=gates,
        graphs=graphs,
        separate=plan.independent,
        window=dict(step=4070116, segment=port, resume=4070117),
    )


def _check_target(index, key):
    step = index.steps[key]
    objective = step["city_objective"]
    objects = objective["objects"]
    section = objective["section"]
    kind = 12 if key in (4070101, 4070111, 4070118) else 3 if key == 4070210 else 1
    require(
        tuple(step["city_targets"]) == _TARGETS[key] == tuple(o["tag"] for o in objects)
        and objective["target_key"] == step["city_path"]["label_key"] == f"QuestTarget_{key}"
        and objective["description_key"] == f"QuestDesc_{key}"
        and _GOALS[key] in objective["description"]
        and objective["kind"] == kind
        and objective["sections"] == [section]
        and all(o["location"]["section"] == section and o["name"] for o in objects)
        and not step["city_events"],
        "任务目标、地区或交互配置变更",
    )
    return objects


def _cue(index, rows, number, role="related", **options):
    token = number if isinstance(number, str) else f"perform:{number}"
    item = index.media[token]
    if item["kind"] not in ("Video", "Comic"):
        require(
            item["scenes"] and all(s["chapter"] == "Chapter070" for s in item["scenes"]),
            "跨章节同号对白",
        )
        prefix = f"Main_{item['kind']}_Chapter070_{token.split(':')[1]}_"
        require(
            all(rows[k]["source_key"].startswith(prefix) for k in item["lines"]),
            "本章原文与演出编号不符",
        )
    return dict(role=role, **scene(index, rows, token, **options))


def _title_choice(index, rows, token, title):
    for side in ("F", "M"):
        options = [r["text"] for r in reading(index.media[token], rows, side) if r.get("_choice")]
        require(options == [title], "单选项不符")


def _family(index, rows, key, objects):
    speakers = sibling_targets(index, objects)
    require(speakers, "无法独立区分兄妹")
    talk = _cue(index, rows, _SIBLINGS[key], speakers=speakers, first=True)
    result = dict(targets={s: o["tag"] for s, o in speakers.items()}, scenes=[talk])
    if key == 4070101:
        decisions(talk, "EnterMainQuest", confirm=True)
    elif key in (4070111, 4070118):
        link = index.steps[key]["city_departure"]
        transition = 8070108 if key == 4070111 else 8070112
        decisions(talk, "EnterMainQuest", confirm=True, transition=transition)
        require(
            link["media"] == talk["media"]
            and link["targets"] == result["targets"]
            and link["choice"]["transition"] == transition
            and link["following"] == index.steps[key]["city_path"]["next"][0]
            and link["encounter"] in [r["media"] for r in index.steps[link["following"]]["city_clues"]],
            "相邻会合或出发确认不符",
        )
        arrival = _cue(index, rows, link["encounter"], "arrival")
        if key == 4070111:
            # The cutaway to Vivian and Sjal is played *before* Vivian
            # asks the protagonist to take the photo, not afterwards.
            flashback = _cue(index, rows, 10700170, "replay")
            result["scenes"].append(flashback)
            result["recordings"] = [recording(index, 12210706, 4070115, 0, [flashback["media"]])]
        if key == 4070118:
            decisions(arrival, "EnterHollowQuest", confirm=False)
            result["commission"] = commission(index, key, 4070119)
        result["scenes"].append(arrival)
    elif key == 4070108:
        result["scenes"].insert(0, _cue(index, rows, "ongoing:110701008", "lead_in"))
        ready = _cue(index, rows, 807013011, "arrival")
        require(
            ready["media"] in [c["media"] for c in index.steps[4070109]["city_clues"]],
            "进空洞前对话变更",
        )
        decisions(ready, "EnterHollowQuest", confirm=False)
        result["commission"] = commission(index, key, 4070109)
        result["recordings"] = [
            recording(index, 12210703, key, 4, ["perform:10700100"]),
            recording(index, 12210704, 4070109, 0, [talk["media"], "perform:10700120"]),
        ]
        result["scenes"].append(ready)
    elif key == 4070120:
        _title_choice(index, rows, talk["media"], "（上楼休息）")
        result["recordings"] = [recording(index, 12210711, 4070119, 3, ["perform:10700390"])]
        require(
            any(c["media"] == "perform:807013022" for c in index.steps[4070121]["city_clues"]),
            "上楼后续不符",
        )
    elif key == 4070307:
        for side in ("F", "M"):
            require(
                any("仪玄" in r["text"] for r in reading(index.media[talk["media"]], rows, side)),
                "插曲人物与正文不符",
            )
    return result


def _loading(cue, transition, at):
    for route in cue["routes"].values():
        marks = route.get("loading", ())
        require(
            len(marks) == 1 and marks[0]["transition"] == transition and marks[0]["at"] == at,
            "过渡旁白与脚本地址不符",
        )


def _sofa(index, rows, obj):
    require(
        obj["position"] == "Workshop_NPCPos_TimeMachine"
        and obj.get("interactions") == [dict(id=10000020, key="InteractDes_1027", name="休息")],
        "沙发缺少默认休息交互",
    )
    bed = _cue(index, rows, 807013030)
    _title_choice(index, rows, bed["media"], "现在就休息")
    _loading(bed, 8070121, [1, 0])
    require(
        all(p == [1, 0] for p in all_paths(index, bed["media"], "exit", 8070121).values()),
        "休息后转场不符",
    )
    replay = recording(
        index,
        12210701,
        4070104,
        0,
        ["perform:50700001", "perform:10700010", "perform:10700020"],
    )
    return dict(
        scenes=[
            bed,
            _cue(index, rows, 50700001, "replay"),
            _cue(index, rows, 10700010, "replay"),
        ],
        recordings=[replay],
    )


def _conversation(index, rows, key, obj):
    speakers = dict.fromkeys(("F", "M"), obj)
    if key == 4070102:
        visit = _cue(
            index,
            rows,
            10700020,
            speakers=speakers,
            first=True,
            areas=("Street", "Studio"),
        )
        require("_Street_NPCPos_" in obj["position"], "六分街会面地点不符")
        optional = [
            _cue(index, rows, n, role)
            for n, role in (
                (807013002, "passerby"),
                (807014002, "idle"),
                (807013003, "passerby"),
                (807014001, "idle"),
            )
        ]
        return dict(
            scenes=[visit],
            optional=optional,
            recordings=[recording(index, 12210701, 4070104, 2, [visit["media"]])],
        )
    if key == 4070103:
        talk = _cue(index, rows, 807013004, speakers=speakers)
        talk["placement"] = placement(index, key, obj, talk["media"])
        return dict(scenes=[talk])
    require(key == 4070110 and "_SkyScraper_NPCPos_" in obj["position"], "芭莱大厦地点不符")
    scenes = [
        _cue(index, rows, 10700150, speakers=speakers, first=True, areas=("SkyScraper",)),
        _cue(index, rows, 20700001, "replay"),
        _cue(index, rows, 10700160, "replay", speakers=speakers, areas=("SkyScraper",)),
    ]
    return dict(
        scenes=scenes,
        optional=[_cue(index, rows, 807014003, "idle")],
        recordings=[recording(index, 12210705, key, 0, [c["media"] for c in scenes])],
    )


def _photos(index, rows, objects):
    actors = {o["tag"]: o for o in index.diagnostics["city_objectives"]["actors"]}
    routes = []
    # The wrong subjects each hide the other version of Vivian. Follow-up
    # questions look at these tags; no script automatically calls them.
    start = "perform:807013013"
    initial = 600701024
    require(
        any(c["media"] == start for c in index.steps[4070112]["city_clues"]),
        "缺少广场会合",
    )
    here = actors[initial]
    require(here["avatar"] == 1331, "广场会合人物不符")
    for tag in (initial, 600701026, 600701062, 600701063):
        actor = actors[tag]
        require(
            (actor["npc"], actor["avatar"], actor["location"]["area"])
            == (here["npc"], here["avatar"], objects[0]["location"]["area"]),
            "广场交谈对象不一致",
        )
    for obj, record, group in zip(objects, (614, 615, 616), (139, 140, 143), strict=True):
        require(
            obj.get("subjects") == [dict(record=record, group=group, point="Photo_Head01")],
            "拍照对象与分组不符",
        )
    require(
        objects[0]["name_key"] == "NPC_Bird_Size03_01"
        and objects[1]["name_key"] == "NPC_Bird_Size02_01"
        and objects[2]["name"] == "企鹅布",
        "拍摄对象身份变化",
    )
    for tag, ambient, follow, number, obj, change, hide in (
        (initial, 807014005, 807013026, None, None, None, None),
        (600701062, 807014006, 807013027, 807013024, objects[1], 8070115, 600701063),
        (600701063, 807014007, 807013028, 807013025, objects[2], 8070116, 600701062),
    ):
        cue = _cue(
            index,
            rows,
            follow,
            "optional_reply",
            speakers=dict.fromkeys("FM", actors[tag]),
        )
        source = start
        if number:
            photo = _cue(index, rows, number, "optional_photo")
            _loading(photo, change, [0, 6])
            source = photo["media"]
            hidden = [initial, hide]
            for other in hidden:
                require(
                    all(a == [0, 6] for a in all_paths(index, source, "hide", other).values()),
                    "互斥交谈状态变化",
                )
            photo.update(subject=obj["tag"], show=tag, hide=hidden)
            routes.append(photo)
        idle = _cue(index, rows, ambient, "idle")
        idle["state_hint"] = tag
        routes.append(idle)
        cue["visibility"] = dict(
            source=source,
            tag=tag,
            show=all_paths(index, source, "show", tag),
            look=all_paths(index, cue["media"], "look", tag),
        )
        routes.append(cue)
    crow = _cue(index, rows, 807013014, speakers=dict.fromkeys("FM", actors[600701026]))
    _loading(crow, 8070110, [0, 10])
    token = crow["media"]
    show = all_paths(index, token, "show", 600701026)
    hide = all_paths(index, token, "hide", 600701026)
    require(
        all(
            show[s] == [0, 5] and hide[s] == [0, 10] and [0, 5] < crow["routes"][s]["speech"]["at"] < [0, 10]
            for s in ("F", "M")
        ),
        "找到乌鸦前后动作不符",
    )
    crow.update(
        subject=objects[0]["tag"],
        placement=placement(index, 4070113, objects[0], token),
        visibility=dict(tag=600701026, show=show, hide=hide),
    )
    return dict(scenes=[crow], optional=routes)


def _port(index, rows, obj):
    journey = commission(index, 4070209, 4070210)
    require(journey["event"] == 10106003 and journey["mission"] == 10010704, "港口委托变更")
    state(index.steps[4070209], "completion", 10010703)
    speakers = dict.fromkeys(("F", "M"), obj)
    aside = _cue(index, rows, "ongoing:110701024", "lead_in")
    talk = _cue(index, rows, 10700270, speakers=speakers, areas=("Port",) * 4)
    discussion = _cue(index, rows, 807023010, "reported", speakers=speakers, first=True)
    discussion["placement"] = placement(index, 4070210, obj, discussion["media"])
    link = index.steps[4070210]["legacy"][0]
    battle = next(linked_battles(index, link))
    stages = battle.trace(index.legacy)["stages"]
    require(len(stages) == 1 and stages[0]["area"] == 0, "港口关卡分区不符")
    calls = stages[0]["calls"]
    nodes = {c["node"]: c for c in calls}
    require(
        len(nodes) == len(calls) == 3
        and {k: c["ids"] for k, c in nodes.items()} == {21: [807023008], 38: [807023009], 53: [10700280]},
        "港口关卡调用变更",
    )
    order = [[k, v] for k in sorted(nodes) for v in sorted(nodes[k].get("before", ())) if v in nodes]
    require(
        order == [[21, 38], [21, 53]] and not stages[0]["ordered"],
        "港口关卡先后约束变更",
    )
    through = {}
    for n, trigger, port in (
        (21, 18, "OnInteract"),
        (38, 35, "OnInteract"),
        (53, 48, "TriggerEnter"),
    ):
        call = nodes[n]
        history = dict(zip(call["path"], call["ports"]))
        require(
            history.get(trigger) == port and (n == 21 or history.get(21) == "onChatUIClosed"),
            "港口交互或对白关闭条件不符",
        )
        through[n] = dict(node=n, media=f"perform:{call['ids'][0]}", trigger=trigger, port=port)
    replay = recording(index, 12210709, 4070117, 0, [talk["media"], "perform:10700280", *battle.after])
    return dict(
        scenes=[aside, talk, discussion],
        recordings=[replay],
        commission=journey,
        level=dict(calls=list(through.values()), precedes=order, after=list(battle.after)),
    )


def _cases(index, rows, order):
    for key in order:
        if key not in _TARGETS:
            continue
        objects = _check_target(index, key)
        if key in _SIBLINGS:
            evidence = _family(index, rows, key, objects)
        elif key == 4070125:
            evidence = _sofa(index, rows, objects[0])
        elif key == 4070113:
            evidence = _photos(index, rows, objects)
        elif key == 4070210:
            evidence = _port(index, rows, objects[0])
        else:
            evidence = _conversation(index, rows, key, objects[0])
        yield (
            key,
            {
                "context_only": True,
                "sources": [SOURCES[n] for n in _REVIEW[key]],
                **evidence,
            },
        )


def reviewed_digest(index, rows, tokens):
    """Fingerprint the actual routed text, not just counts and endpoint IDs."""
    payload = []
    for token in sorted(set(tokens)):
        item = index.media[token]
        sources = [rows[k] for k in item["lines"]]
        for side in ("F", "M"):
            selected = {r["line_id"]: r for r in select_route(sources, side)}
            routed = reading(item, selected, side)
            require(routed, f"{token} 缺少{side}视角原文")
            lines = [
                [
                    r.get(k)
                    for k in (
                        "source_key",
                        "speaker",
                        "text",
                        "_address",
                        "_depth",
                        "_choice",
                    )
                ]
                for r in routed
            ]
            script = item.get("dialogue", {}).get(item.get("assets", {}).get(side), {})
            tips = [[a["source_key"], a["text"], a["at"]] for a in script.get("loading", ())]
            payload.append([token, side, lines, tips])
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


def route_rows(index, corpus):
    route = _path(index)
    cases = dict(_cases(index, corpus, route["order"]))
    require(cases.keys() == _TARGETS.keys(), "尾音对照步骤不全")
    tokens = [cue["media"] for case in cases.values() for cue in related_scenes(case)]
    digest = reviewed_digest(index, corpus, tokens)
    require(digest == _REVIEW_TEXT, "尾音对白内容变化，需要重新对照顺序")
    return dict(steps=list(cases), text_sha256=digest, **route), cases


def connect_epilogue(index, rows):
    if "points" not in index.diagnostics.get("city_objectives", {}) or not _TARGETS.keys() <= index.steps.keys():
        return
    # The opening movie uses C058 subtitles and the comic uses its own UUIDs.
    try:
        report, cases = route_rows(index, rows)
    except (KeyError, TypeError, IndexError, ValueError, StopIteration) as exc:
        index.diagnostics["epilogue_route"] = {
            "status": "unavailable",
            "reason": str(exc) or type(exc).__name__,
        }
        return
    for key, case in cases.items():
        index.steps[key]["city_reading"] = case
    index.diagnostics["epilogue_route"] = report


def verify_epilogue(index, corpus):
    report = index.diagnostics.get("epilogue_route", {})
    actual = {key: s["city_reading"] for key, s in index.steps.items() if "city_reading" in s}
    if not actual and (not report or report.get("status") == "unavailable"):
        return
    try:
        path, expected = route_rows(index, corpus)
    except (KeyError, TypeError, IndexError, ValueError, StopIteration) as exc:
        raise ValueError(f"尾音主城对照证据不完整 {exc}") from exc
    require(
        expected == actual and path == report,
        "尾音主城对照与任务进度、脚本或分支证据不符",
    )


def related_scenes(case):
    return [*case.get("scenes", ()), *case.get("optional", ())]
