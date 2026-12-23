"""Independent cross-checks for the Chapter070 interlude and its returns to the city."""

from __future__ import annotations

from math import dist

from .city_route import all_paths, commission, require, sibling_targets, state
from .voice import reading


def journey_path(index, report):
    """Follow explicit next pointers, cross-checking the earlier reference and later gate."""
    order = report["order"]
    root, end = 1070101, 1070401
    require(
        state(index.journey[root], "completion", 40655)["condition"] == report["gates"][0]["condition"]
        and state(index.journey[end], "completion", 40701)["condition"] == report["gates"][2]["condition"],
        "旅程起终点和任务开启条件冲突",
    )
    result = []
    node = root
    seen = set()
    while node != end:
        require(node not in seen, "旅程中存在循环")
        seen.add(node)
        (node,) = index.journey[node]["next"]
        if node == end:
            break
        step = index.journey[node]["milestone"]["step"]
        n = order.index(step)
        require(n > 0, "缺少委托前一步")
        link = commission(index, order[n - 1], step)
        require(link["journey"] == node, "旅程与实际委托不符")
        result.append(link)
    require(
        [r["step"] for r in result] == [4070122, 4070109, 4070209, 4070210, 4070119],
        "旅程中的五项委托与任务窗口不符",
    )
    return result


def photo_feedback(index):
    """Which companions appear beside each Vivian, independently of dialogue order."""
    actors = {o["tag"]: o for o in index.diagnostics["city_objectives"]["actors"]}
    groups = (
        (807013024, 600701062, (600701065, 600701066, 600701067), "NPC_Bird_Size02_"),
        (807013025, 600701063, (600701068, 600701069, 600701070, 600701071, 600701072), "NPC_Bird_Size01_"),
    )
    result = []
    for i, (number, tag, companions, prefix) in enumerate(groups):
        token = f"perform:{number}"
        shown = [tag, *companions]
        other = groups[1 - i]
        hidden = [600701024, other[1], *other[2]]
        actor = actors[tag]
        for action, tags in (("show", shown), ("hide", hidden)):
            for target in tags:
                require(
                    all(at == [0, 6] for at in all_paths(index, token, action, target).values()),
                    "拍照后的对象组没有同时切换",
                )
        points = []
        for other_tag in companions:
            other_actor = actors[other_tag]
            require(
                other_actor["name_key"].startswith(prefix)
                and other_actor["location"]["area"] == actor["location"]["area"],
                "拍照反馈鸟群不符",
            )
            points.append(round(dist(other_actor["location"]["xyz"], actor["location"]["xyz"]), 3))
        result.append(dict(media=token, at=[0, 6], visible=shown, hidden=hidden, distances=points))
    return result


def _dialogue_line(index, corpus, token, part, words):
    result = {}
    for side in "FM":
        lines = reading(index.media[token], corpus, side)
        (hit,) = (r for r in lines if r["source_key"].endswith(part))
        require(all(word in hit["text"] for word in words), "藏品线索与原文冲突")
        result[side] = hit["line_id"]
    return dict(media=token, lines=result)


def _pendant(index, corpus):
    # Two separate item descriptions. The condition controls access to the
    # record; it does not tell us which script actually opened the pendant.
    clues = {c["id"]: c for c in index.diagnostics["city_objectives"]["clues"]}
    early, late = clues[1031], clues[1032]
    require(
        early["name"] == late["name"] == "精致的收藏品"
        and "空心" in early["description"]
        and "牲鬼核心" not in early["description"]
        and "牲鬼核心" in late["description"]
        and early["scope"] == "mission"
        and late["scope"] == "step"
        and (early["quest"], late["quest"]) == (10010603, 4070116)
        and early["state"] == late["state"] == 3
        and state(index.steps[4065144], "completion", early["quest"])["condition"] == early["condition"]
        and late["condition"] == 1040140716,
        "藏品的两个解锁条件不符",
    )
    resume = state(index.steps[late["quest"]], "completion", 40702)
    mention = _dialogue_line(index, corpus, "perform:10700160", "_036", ("薇薇安", "藏品", "桌子"))
    reveal = _dialogue_line(index, corpus, "perform:10700320", "_042", ("吊坠", "暗扣", "牲鬼核心"))
    return dict(earlier=dict(**early, scene=mention), later=dict(**late, scene=reveal), requires=resume)


def _return_home(index):
    # Read the enabled exit at the previous conversation. The two departure
    # labels 8070108 and 8070112 are disabled and cannot provide coordinates.
    obj = index.diagnostics["city_objectives"]
    token = "perform:807013034"
    exit_id = 8070122
    nodes = all_paths(index, token, "exit", exit_id)
    point = index.legacy[f"transition:{exit_id}"]["position"]
    require(
        point.endswith("_B180_InDialog_1") and token in [v["media"] for v in index.steps[4070117]["city_clues"]],
        "回到录像店的有效转场不符",
    )
    loc = obj["points"][point]
    distances = {}
    for step in index.steps.values():
        if step.get("parent") not in (40701, 40703):
            continue
        candidates = sibling_targets(index, step.get("city_objective", {}).get("objects", []))
        for side, target in candidates.items():
            target_loc = target["location"]
            if (loc["area"], loc["section"]) == (target_loc["area"], target_loc["section"]):
                distances.setdefault(side, []).append(
                    dict(
                        step=step["id"], tag=target["tag"], distance=round(dist(target_loc["xyz"], loc["xyz"]), 3)
                    )
                )
    for side in "FM":
        items = sorted(distances[side], key=lambda r: r["distance"])
        require(
            len(items) >= 2 and items[0]["step"] == 4070118 and items[0]["distance"] < items[1]["distance"],
            "前一段有效转场不能独立区分下一次兄妹交谈",
        )
        distances[side] = items
    return dict(source=token, transition=exit_id, point=point, at=nodes, comparisons=distances)


def _rest(index):
    (bed,) = index.steps[4070121]["city_objective"]["objects"]
    (clue,) = index.steps[4070121]["city_clues"]
    (action,) = clue["actions"]
    require(
        bed["tag"] == action["target"] == 1017
        and clue["media"] == "perform:807013022"
        and action["action"] == "journey"
        and action["value"] == 1070401
        and action["quest"] == 40701
        and action["via"] == 4070119
        and not action["conditional"]
        and bed["position"] == action["position"]
        and bed["alternate"]["position"] == action["alternate"]
        and bed["location"]["area"] == bed["alternate"]["location"]["area"] == 2003
        and bed["interactions"] == [dict(id=10000035, key="InteractDes_1027", name="休息")],
        "楼上卧室与旅程终点不符",
    )
    return dict(
        tag=bed["tag"],
        interaction=bed["interactions"][0]["id"],
        positions={"M": bed["position"], "F": bed["alternate"]["position"]},
        journey=action["value"],
    )


def _poses(index):
    # Separate instances of the same speaker. The two port actors have the
    # same name and body but different default animation and position.
    dream, awake = (index.steps[k]["city_objective"]["objects"][0] for k in (4070209, 4070210))
    require(
        dream["npc"] == awake["npc"]
        and dream["tag"] != awake["tag"]
        and dream["location"]["area"] == awake["location"]["area"]
        and dream["location"]["xyz"] != awake["location"]["xyz"],
        "港口的两处莱卡恩不再可区分",
    )
    result = []
    for actor in (dream, awake):
        pose = actor["pose"]
        (param,) = (v for v in pose["parameters"] if v["key"] == "Int_MainCityAnimParam" and v["kind"] == "1")
        result.append(dict(tag=actor["tag"], pose=pose["id"], parameter=param["value"]))
    require(result[0]["parameter"] != result[1]["parameter"], "港口姿态参数相同")
    return result


def city_transitions(index, corpus, report):
    """Keep independent clues optional, e.g. if some startup tables are absent."""
    result = dict(commissions=journey_path(index, report))
    tables = set(index.diagnostics["city_objectives"]["tables"])
    if {"ClueConfig", "ConditionConfig"} <= tables:
        result["pendant"] = _pendant(index, corpus)
    if "MainCityObjectState" in tables:
        result["port_actors"] = _poses(index)
    if {"TransitionConfig", "NPCTransformSplit"} <= tables:
        result["home"] = _return_home(index)
        result["rest"] = _rest(index)
    return result
