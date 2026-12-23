"""Readable city conditions, with the exact pins and operands available on demand."""

from __future__ import annotations


def _gate_text(test: dict, detail: bool) -> str:
    kind = test["type"]
    if kind == "position":
        return "调整站位完成"
    if kind == "move":
        return "移动结束"
    if kind == "range":
        target = f"NPC `{test['npc']}`" if detail else "同行角色"
        suffix = f"（`{test['point']}`，半径 {test['radius']:g}）" if detail else ""
        return f"玩家和{target}都进入指定范围{suffix}"
    parts = []
    for check in test["tests"]:
        axis = "水平距离" if check["axis"] == "XZDistance" else "高度差"
        op = "小于" if test["op"] == "lt" else "大于"
        if len(test["tests"]) == 1 and test["port"] == "OnFalse":
            op = "不小于" if test["op"] == "lt" else "不大于"
        point = f"到 `{check['point']}` 的" if detail else ""
        parts.append(f"{point}{axis}{op} {check['radius']:g}")
    statement = " 且".join(parts)
    if len(parts) > 1 and test["port"] == "OnFalse":
        statement = f"未同时满足（{statement}）"
    if test["port"] == "OnTrigger":
        statement = "等到" + statement
    return statement


def _staging_text(items, detail):
    parts = []
    queued = []

    def ready():
        if queued:
            count = len(queued)
            parts.append("等场景角色就绪" if count == 1 else f"依次等 {count} 个场景角色就绪")
            queued.clear()

    for item in items:
        if item["kind"] == "CreateMainCityNpc":
            queued.append(item["npc"])
            continue
        ready()
        if item["kind"] == "WaitNode":
            parts.append(f"等待 {item['seconds']:g} 秒")
        elif item["kind"] == "ChangeToFocusAroundCamera":
            parts.append("切换到聚焦镜头")
        elif item["kind"] == "ResumeCamera":
            parts.append("恢复镜头")
    ready()
    result = ["，再".join(parts)]
    if detail:
        result.append(
            " → ".join(
                f"`{e['node']}.{e['kind']}.{e['port']}`" + (f"（对象 `{e['npc']}`）" if "npc" in e else "")
                for e in items
            )
        )
    return result


def cue_text(cue: dict, detail: bool = False) -> list[str]:
    """Render conditions on this call only. An opening on another arm has its own label."""
    notes = []
    if interaction := cue.get("interaction"):
        if route := interaction.get("patrol"):
            notes.append(f"跟随带路角色经过 {len(route['points'])} 个路径点。等角色在终点站好，与目标人物交谈。")
            if detail:
                notes.append(
                    f"`{route['loop']}` 依次取点，`{route['check']}` 检查带路角色 `{route['guide']}` 与当前点的水平距离小于 {route['radius']:g}，`{route['condition']}` 为真才走 `{route['move']}.OnFinish`"
                )
        else:
            notes.append("目标人物就绪后注册交互，玩家与其交谈时触发")
        if detail:
            notes.append(
                f"对象 `{interaction['npc']}`　`{interaction['spawn']}.OnEntityReady` → 注册交互 `{interaction['interact']}` → `{interaction['register']}.OnInteract` → `{interaction['call']}.PerformChat`"
            )
    if join := cue.get("wait"):
        items = join["inputs"]
        actors = [i["actor"] for i in items if "actor" in i]
        if any("empty_list" in item for item in items):
            notes.append("脚本等待移动结束，另一路对白列表为空。空列表的结束信号仍需实机核实。")
        elif len(items) == 3 and len(set(actors)) == 2 and "player" in actors:
            notes.append("等前一段对白结束，且玩家和同行角色都移动完毕")
        else:
            notes.append(f"等 {len(items)} 项操作全部结束")
        if detail:
            signals = "、".join(f"`{i['node']}.{i['port']} → {i['slot']}`" for i in items)
            notes.append(f"{signals} → `{join['node']}.onAllFinish`")
            if shared := join.get("shared_outputs"):
                notes.append("同一输出有多条连线　" + "、".join(f"`{k}.{port}`" for k, port in shared))
    if previous := cue.get("after"):
        suffix = f"（`{previous['node']}.{previous['port']}`，{'、'.join(previous['calls'])}）" if detail else ""
        notes.append("先等前一段对白结束" + suffix)
    if actions := cue.get("staging"):
        notes.extend(_staging_text(actions, detail))
    if routes := cue.get("approaches"):
        alternatives = [
            " → ".join(_gate_text(test, detail) for test in route) or "另一路未见上述条件" for route in routes
        ]
        if len(routes) == 1:
            notes.extend(alternatives)
        elif not detail and len(routes) == 2 and all(route and route[0]["type"] == "distance" for route in routes):
            paths = sorted(routes, key=lambda r: r[0]["port"] != "OnTrue")
            if (
                paths[0][0]["node"] == paths[1][0]["node"]
                and paths[0][0]["port"] == "OnTrue"
                and paths[1][0]["port"] == "OnFalse"
                and len(paths[0][0]["tests"]) == 1
                and paths[0][0]["op"] == "lt"
                and [v["type"] for v in paths[0][1:]] == ["position"]
                and [v["type"] for v in paths[1][1:]] == ["distance"]
                and paths[1][1]["port"] == "OnTrigger"
            ):
                notes.append("已经靠近时，调整站位后继续。离得较远时，等走到指定位置并满足距离条件再继续。")
            else:
                notes.append("两条路线汇入同一段对白　" + " / ".join(alternatives))
        else:
            notes.append("以下路径均可抵达　" + " / ".join(alternatives))
    if arm := cue.get("parallel"):
        notes.append(
            "两条分支各自触发，未发现需要等另一段播完的条件"
            + (f"（`{arm['fork']}.{arm['arm']}`）" if detail else "")
        )
    if detail and (local := cue.get("local")):
        notes.append(f"脚本内未改写的参数 `{local['variable']} = {local['value']}`")
    return notes


def opening_text(side: dict, detail: bool = False) -> str:
    condition = "出发时的条件对白，与带路分支分别触发"
    if detail:
        condition += f"（`{side['fork']}.Then_0 → {side['guard']}.OnTrue → {side['node']}.ShowOngoing`，`{side['variable']}`）"
    return condition
