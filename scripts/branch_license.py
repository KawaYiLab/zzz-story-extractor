"""Check the end of Chapter 3 and the two distinct business license conversations."""

from __future__ import annotations

from scripts.branch_history import BASELINE, digest
from scripts.branch_state_checks import _rule, _versions
from scripts.branch_state_history import LICENSE, NIGHT, RELATED, state_reads
from zzz_story.playback.city_route import require
from zzz_story.playback.dialogue_graph import control_graph


def night_choice(proof, side, effects):
    """The exit is requested BEFORE writing the result. The decline branch ends separately."""
    nodes, links = control_graph(proof["sections"], side)
    expected = [
        ("timeline", [1, 1]), ("post", [1, 2]), ("timeline", [2, 4]), ("journey", [2, 5]),
        ("exit", [3, 0]), ("write", [3, 1]), ("write", [4, 0]),
    ]
    require([(e["kind"], e["at"]) for e in effects] == expected, "第三章睡前的界面事件顺序不符")
    _, post, _, journey, leave, yes, no = effects
    require(all(e["paths"] == [[dict(at=[0, 1], branch=int(e is no))]] for e in effects)
            and post["post"] == 3010 and (journey["start"], journey["end"]) == (1030101, 1030401)
            and leave["transition"] == 10328 and links[3, 0] == [(3, 1)]
            and nodes[3, 1] == {"set": {"TalkChoosen": 1}} and not links[3, 1]
            and nodes[4, 0] == {"set": {"TalkChoosen": 0}} and not links[4, 0]
            and yes["when"] == leave["when"] and no["when"] == leave["otherwise"],
            "第三章睡前的选项、帖子、旅程或转场不符")
    timeline = "Cutscene_Overnight_MainCharacter_02" + ("F" if side == "F" else "")
    require([(r["timeline_key"], r["op"], r["wait"]) for r in proof["timeline_calls"]]
            == [(timeline, "play", False), (timeline, "stop", False)], "过夜演出起止不符")
    return dict(kind="transition", conditional=True, when=yes["when"], otherwise=no["when"],
                local_variable="TalkChoosen", transition=10328, at=[3, 0], quest_write_verified=False,
                timeline=timeline, post=3010, journey=[journey["start"], journey["end"]],
                branches=[{k: w[k] for k in ("at", "value", "paths", "when")} for w in (yes, no)])


def _neighbor_checks(index, quests, snapshots, groups, versions):
    for key, expected in _versions(groups, "相邻任务", versions).items():
        step, quest = index.steps[int(key)], quests[int(key)]
        for field in ("previous", "next"):
            require(expected[field] == step["city_path"][field] == quest[field], "相邻目标任务连接不符")
        rules = {int(k): r for k, r in expected["gates"].items()}
        for field in ("activation", "completion"):
            _rule(step[field], expected[field], state_reads(expected[field], rules))
    require(len(groups) == 1, "相邻任务的条件有不同版本")
    matches = {}
    for key in RELATED:
        step, quest = index.steps[key], quests[key]
        current = [step["city_path"]["label_key"], step["parent"], step.get("city_targets", [])]
        texts = [digest(" ".join(quest[f].split())) for f in ("description", "target")]
        require(all(s["related"][key][:3] == current for s in snapshots.values()), "相邻目标、父任务或对象变化")
        matches[key] = [v for v, s in snapshots.items() if s["related"][key][3:] == texts]
        require(BASELINE in matches[key], "相邻目标与基线说明不同")
    return matches


def _sleep_settings(snapshots, settings):
    for state in snapshots.values():
        named, used = (state["transitions"][n] for n in (10317, 10328))
        require(named[:2] == [True, "Workshop_PlayerPos_Quest10020399"]
                and used[:2] == [True, "Workshop_PlayerPos_ToDownStairs"]
                and named[2:] == used[2:] and used[2:4] == [10317, "MainChat_Chapter03_0047_08"],
                "卧室的两种转场不再共用提示或落点变化")
    if settings:
        require(settings[10317]["current"]["loading"] == settings[10328]["current"]["loading"],
                "当前卧室转场提示不同")
    return dict(requested=10328, named_only=10317, shared_tip=10317, current_settings_checked=bool(settings),
                versions=list(snapshots), trigger_verified=False)


def check_license(index, quests, tasks, source, snapshots, chapters):
    checks = source["state_checks"]
    matches = _neighbor_checks(index, quests, snapshots, checks["related"], list(source["snapshots"]))
    last = chapters["Chapter03"][-1]
    rest = last["blocks"][-1]
    require(last["steps"] == list(NIGHT) and rest["folded"] and len(rest["scenes"]) == 1
            and rest["scenes"][0]["media"] == "perform:30300047"
            and rest["scenes"][0]["facts"]["city"]["steps"] == [10020333], "卧室场景已不在第三章末段")
    window = (10020400, 4030102)
    for state in snapshots.values():
        rows = state["tasks"]
        require(rows[10020399][:2] == [[], [10020400]] and rows[10020400][:2] == [[10020399], [4030102]]
                and rows[4030102][:2] == [[10020400], []] and rows[10020332][:2] == [[], []],
                "幕间独立目标被串入主线")
    _rule(index.steps[10020332]["activation"], "1040140380", [[1040140380, window[0], 3]])
    _rule(index.steps[10020332]["completion"], "1040140381", [[1040140381, window[1], 1]])
    _rule(index.steps[4030104]["completion"], "1040140172", [[1040140172, 1800001, 3]])
    require(all(index.steps[n]["parent"] == 40301 for n in LICENSE)
            and index.steps[4030102]["parent"] == index.steps[10020399]["parent"] == 100303001
            and index.steps[4030102]["city_targets"] != index.steps[4030127]["city_targets"]
            and quests[4030102]["target"] == quests[4030127]["target"]
            and quests[4030102]["description"] != quests[4030127]["description"], "两次执照交谈的对象或说明不符")
    for group in checks["journey"]:
        end = group["data"]["1030401"]
        require(end["completion"] == "1040140550" and end["gates"]["1040140550"] == [3014, "ID:10020333|State:3", 1, 2],
                "第三章旅程奖励不再检查休息目标")
    for group in checks["replays"]:
        for episode, step in ((12220701, 4030104), (12220702, 4030104), (12220704, 4030129)):
            entry = group["data"][str(episode)]
            require(entry["tape"] == 20001 and entry["checks"] == [[int(entry["expression"]), step, 3]],
                    "卧底蓝调的回放进度不同")
    tasks[10020399]["playback"]["sleep"] = _sleep_settings(snapshots, source["transition_configurations"])
    tasks[10020332]["playback"]["window"] = dict(after=window[0], active=window[1], trigger_verified=False)
    source["license"] = dict(previous=list(NIGHT), special=list(LICENSE), matching_text=matches,
                             shared_unlock=[12220701, 12220702], trigger_verified=False)
