"""Playback windows for the first-season finale, kept separate from the client call graph.

A section is a reading position, never an inferred activation. Client callbacks,
replay entries, and the published walkthrough can each support different facts.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from .city_effects import actions_for
from .city_route import all_paths, decisions, require, scene, state
from .city_timeline import task_city
from .epilogue_route import SOURCES, related_scenes, reviewed_digest
from .epilogue_search import search_paths
from .epilogue_states import city_transitions, photo_feedback
from .epilogue_view import TITLES
from .legacy import linked_battles
from .legacy_order import archive_matches, between_entries
from .level_dialogue import task_dialogue
from .plan import chapter_plan, gate
from .voice import reading


@dataclass(frozen=True)
class Block:
    """A reviewed group. A folded group is not a prerequisite of the following group."""

    title: str
    tokens: tuple[str, ...]
    folded: bool = False


@dataclass(frozen=True)
class Window:
    steps: tuple[int, ...]
    title: str
    refs: tuple[int, ...]
    blocks: tuple[Block, ...] = ()
    note: str = ""


def _play(*ids, title="", folded=False):
    return Block(title, tuple(f"perform:{n}" for n in ids), folded)


def _walk(*ids, title="", folded=False):
    return Block(title, tuple(f"ongoing:{110701000 + n}" for n in ids), folded)


def _case(key, *blocks, steps=(), note=""):
    return Window((key, *steps), TITLES[key], (), blocks, note)


# Keep the displayed order explicit. No sorting on a step, resource or line ID.
# Replayed entries are checked below against the entire tape in both views.
_WINDOWS = (
    _case(4070101),
    _case(4070125),
    _case(4070102),
    _case(4070103),
    Window(
        (4070104,),
        "芭莱大厦 · 决定合作",
        (1,),
        (
            _play(807013005, title="向莱卡恩说明决定"),
            _play(10700030),
            _play(807013006, title="莱卡恩告辞"),
        ),
    ),
    Window(
        (4070122,),
        "空洞 · 寻找休眠的牲鬼",
        (1, 2),
        (
            _play(807013023, title="准备出发"),
            _walk(101),
            _play(10700040, 10700045),
            _walk(105),
            _play(807013033, title="又一处空置地点"),
            _walk(103, 106, 107),
            _play(10700050),
            _walk(108),
            _play(10700060),
        ),
    ),
    Window(
        (4070124, 4070105),
        "光映广场 · 薇薇安的老朋友",
        (3,),
        (
            _play(807013008, 807013031, title="准备打探消息"),
            _walk(6, title="跟随薇薇安"),
            _play(10700070),
        ),
        "离开空洞后到广场会合。选择稍等时，先留在准备环节。",
    ),
    Window(
        (4070106,),
        "广场 · 一丁尼布的情报",
        (3,),
        (
            _walk(7),
            _play(807013009),
        ),
    ),
    Window(
        (4070107,),
        "儿童沙堆 · 虚弱的男人",
        (3,),
        (
            _walk(43),
            _play(807013010),
            _play(10700080, 50700002, 10700090, 10700100),
        ),
    ),
    _case(4070108),
    Window(
        (4070109,),
        "空洞 · 阻止交易",
        (4,),
        (
            _play(10700120),
            _walk(206, 201, 204, 203, 205, 202, title="追踪交易双方"),
            _walk(207, 208, title="靠近箱子"),
            _play(10700130, 10700135),
            _walk(209, 210, 211),
            _play(50700003, 10700140),
        ),
    ),
    _case(4070110, steps=(4070126,)),
    _case(4070111, steps=(4070112,)),
    _case(4070113),
    Window(
        (4070114,),
        "录像店 · 修复监控录像",
        (6,),
        (
            _play(807014004, title="等候修复时的交谈", folded=True),
            _play(10700180),
            _play(807013015, title="临时补习晚宴礼仪"),
        ),
    ),
    Window((4070123,), "傍晚 · 准备赴宴", (6,), (_play(807013029),)),
    Window(
        (4070115,),
        "从六分街到拉文洛克宅邸",
        (6,),
        (
            _play(807013016, title="伯顿来接人"),
            _play(10700190, 10700200, 10700210),
        ),
    ),
    Window(
        (4070116, 4070212),
        "插叙 · 回到雨果的视角",
        (6, 7),
        (_play(807013032),),
        "这里转入雨果的经历。主线要等这段故事完成才能继续，切换视角的准确时点仍待核实。",
    ),
    Window(
        (4070201, 4070202),
        "雨果 · 与莱卡恩的约定",
        (7,),
        (
            _walk(42, 13),
            _play(10700220, 10700225, 10700230),
        ),
    ),
    Window(
        (4070203, 4070204),
        "仓库 · 第一次醒来",
        (7, 8),
        (
            _play(10700235),
            _walk(14, 45),
            _play(807023003),
            _play(10700240),
        ),
    ),
    Window(
        (4070205,),
        "第二次醒来 · 寻找塞蕾娜",
        (8,),
        (
            _play(10700245),
            _walk(15, 16),
            _walk(17, 47, title="第一处藏身点"),
            _walk(18, 48, title="第二处藏身点"),
        ),
        "沿两处都调查的路线阅读。途中能否听完每一句，取决于玩家走到哪里。",
    ),
    Window(
        (4070207, 4070208),
        "返回仓库 · 雨果的心魔",
        (8,),
        (
            _walk(19),
            _play(807023005),
            _play(10700250, 10700255),
        ),
    ),
    Window(
        (4070209,),
        "第三次醒来 · 面对自己",
        (8,),
        (
            _play(10700257),
            _walk(20, 46),
            _play(807023007),
            _play(10700260),
            _walk(301, 302, 303, title="与心魔交手"),
            _walk(
                304,
                305,
                306,
                307,
                308,
                309,
                310,
                311,
                312,
                313,
                314,
                315,
                title="心魔倒下之后",
            ),
            _play(10700265, 50700004),
        ),
    ),
    _case(
        4070210,
        _walk(401, 404, title="进入空洞 · 发现工人", folded=True),
        _play(807023008, title="第一处 · 为工人松绑"),
        _walk(407, title="途中遭遇敌人", folded=True),
        _walk(405, title="靠近第二批工人", folded=True),
        _play(807023009, title="交互 · 解救第二批工人", folded=True),
        _walk(402, 403, title="第二次救人后的交谈", folded=True),
        _play(10700280, title="进入指定区域"),
        _walk(406, 408, 409, 410, title="并肩战斗"),
        _play(10700290, 10700300, 10700310),
    ),
    Window(
        (4070211, 4070117),
        "回到当晚 · 离开拉文洛克宅邸",
        (9,),
        (
            _play(20700002, 10700320),
            _play(807013034, title="再听听莱卡恩与雨果的谈话"),
        ),
        "插叙到此结束。接回宅邸里的那声「叔父」，再读一行人回到录像店后的交谈。",
    ),
    _case(4070118),
    Window(
        (4070119,),
        "空洞 · 阻止蒂娜的计划",
        (10, 11),
        (
            _walk(501, 506, 512, 503, 502, 511, 507, 514, 508, title="搜寻药剂"),
            _play(10700330, 10700340),
            _walk(505, 515, 513, 509, 516, 517, title="调查集装箱"),
            _play(807013020, title="救出被困的人们"),
            _play(10700350, 10700360),
            _walk(518, 519, title="追上蒂娜"),
            _play(10700370, 10700380),
            _walk(520),
            _play(50700005, 10700390),
        ),
    ),
    _case(4070120),
    Window((4070121,), "尾声 · 回到卧室", (11,), (_play(807013022),)),
    Window(
        (4070301,),
        "悠然插曲 · 游方闲客",
        (12, 13),
        (_play(807033001),),
        "尾音下主线已经结束。接下来是仪玄来访的独立插曲。",
    ),
    Window(
        (4070302,),
        "报刊亭 · 仪玄来访",
        (12, 13),
        (
            _play(807034001, title="仪玄等候时", folded=True),
            _play(10700400),
        ),
    ),
    Window((4070308,), "录像店 · 仪玄的委托", (12, 13), (_play(807033002),)),
    Window(
        (4070303,),
        "光映广场 · 卜卦与求助",
        (12, 13),
        (
            _play(807034002, title="排队等候的市民", folded=True),
            _play(10700410),
            _play(807033003, title="阿环来求助"),
        ),
    ),
    Window(
        (4070304,),
        "帮奇奇修好网络模块",
        (12, 13),
        (
            _play(807034003, title="修理前的奇奇", folded=True),
            _play(807033004),
            _play(807033005, title="修理成功后"),
        ),
        "小游戏成功才会切换邦布的状态。下段是修好后的对白，接话方式尚未确认。",
    ),
    Window(
        (4070306,),
        "文玩店 · 来日方长",
        (12, 13),
        (
            _walk(41, title="路上的交谈", folded=True),
            _play(10700420, title="两人都到达文玩店附近"),
        ),
        "行进对白和到店判断各自启动。到店前不一定能听完路上的话。",
    ),
    _case(4070307),
)

# The two scripts have the same words on both routes. Count one occurrence
# per awakening, retaining both source identities and not choosing an engine.
_ALIASES = {
    "perform:10700235": "perform:807023002",
    "perform:10700245": "perform:807023004",
    "perform:10700257": "perform:807023006",
}

_REVIEW_TEXT = "d3a23425a8ff6adeabad895decd0428b81f9496ab9a22ad43ed5b39f9ee1d720"


def _sections(index, report):
    require(
        [key for w in _WINDOWS for key in w.steps] == report["order"],
        "尾音顺读不再覆盖当前任务链",
    )
    require(
        [w.steps[0] for w in _WINDOWS if not w.refs] == report["steps"],
        "顺读窗口与对照任务不符",
    )
    for w in _WINDOWS:
        key = w.steps[0]
        case = index.steps[key].get("city_reading", {})
        blocks = []
        if case:
            # Optional conversations are grouped by game state in the case,
            # never flattened into an apparent chain of mandatory scenes.
            if case.get("optional"):
                blocks.append(
                    dict(
                        kind="options",
                        media=[c["media"] for c in case["optional"]],
                        folded=True,
                    )
                )
            blocks.append(dict(kind="review", media=[c["media"] for c in case["scenes"]]))
        for b in w.blocks:
            block = dict(
                kind="walk" if b.tokens[0].startswith("ongoing:") else "scene",
                media=list(b.tokens),
            )
            if b.title:
                block["title"] = b.title
            if b.folded:
                block["folded"] = True
            blocks.append(block)
        section = dict(
            steps=list(w.steps),
            title=w.title,
            blocks=blocks,
            sources=case.get("sources") or [SOURCES[n] for n in w.refs],
        )
        if w.note:
            section["note"] = w.note
        yield section


def sequence_media(windows):
    return [t for w in windows for b in w["blocks"] for t in b["media"]]


def sequence_sources(index):
    windows = index.diagnostics.get("epilogue_sequence", {}).get("windows")
    require(windows, "该包没有可核对的尾音下整章顺读，请使用普通章节或任务查询")
    return set(sequence_media(windows)) | set(_ALIASES.values()) | {"ongoing:110701044"}


def sequence_location(index, token):
    """Return reading context, never a claim that the containing task started this scene."""
    doc = getattr(index, "diagnostics", {}).get("epilogue_sequence", {})
    windows = doc.get("windows", ())
    if not windows:
        return None
    if token == "ongoing:110701044":
        return dict(title="独立任务 · 继续寻找塞蕾娜", steps=[4070206], kind="separate")
    primary = next((source for source, alternate in _ALIASES.items() if token == alternate), token)
    for i, window in enumerate(windows):
        for block in window["blocks"]:
            if primary not in block["media"]:
                continue
            place = dict(title=window["title"], steps=window["steps"], kind=block["kind"])
            if primary != token:
                place["same_text"] = primary
            if block.get("folded"):
                place["conditional"] = True
            if token == "ongoing:110701018":
                place["also"] = 4070206
            if i:
                place["previous"] = windows[i - 1]["title"]
            if i + 1 < len(windows):
                place["next"] = windows[i + 1]["title"]
            return place
    return None


def _replays(index, positions, facts):
    plan = chapter_plan(index, "Chapter070")
    require(len(plan.episodes) == 11, "尾音回放章节数已变化")
    replay = []
    for eid in plan.episodes:
        for pos, entry in enumerate(index.episodes[eid]["entries"]):
            token = entry["media"]
            replay.append(token)
            facts[token]["replay"] = dict(episode=eid, position=pos, unlock=gate(index.steps[eid]))
    require(
        len(replay) == 50 and replay == [t for t in positions if t in facts],
        "回放顺序、归属或重复次数不符",
    )
    hits = archive_matches(index, plan.episodes, plan.keys(index))
    intervals = between_entries(index, plan.episodes, hits)
    require(len(intervals) == 2, "关卡锚点数量变化")
    for interval in intervals:
        entries = index.episodes[interval["episode"]]["entries"]
        i = interval["position"]
        left, right = entries[i]["media"], entries[i + 1]["media"]
        for call in interval["calls"]:
            for t in call["tokens"]:
                require(
                    interval["ordered"] and positions[left] < positions[t] < positions[right],
                    "回放间对白位置冲突",
                )
                facts[t]["between"] = [left, right]


def _city(index, report, positions, facts):
    for key in report["order"]:
        for clue in index.steps[key].get("city_clues", ()):
            require(clue["media"] in positions, "主城场景线索未纳入顺读")
            facts[clue["media"]]["scene_step"] = key
        for cue in related_scenes(index.steps[key].get("city_reading", {})):
            facts[cue["media"]]["review"] = dict(step=key, role=cue["role"], context_only=True)
    for graph in report["graphs"]:
        step = graph["task"]
        if step in report["separate"]:
            continue
        graph_id = graph["id"]
        calls = {c["node"]: c["media"] for c in graph["calls"]}
        require(len(calls) == len(graph["calls"]), "主城同节点存在多个调用")
        for node, token in calls.items():
            require(token in positions, "顺读缺少主城运行图的调用")
            facts[token]["city_call"] = dict(step=step, graph=graph_id, node=node)
        for earlier, later in graph["precedes"]:
            require(
                positions[calls[earlier]] < positions[calls[later]],
                "顺读与主城回调相反",
            )
            facts[calls[later]]["city_after"] = calls[earlier]
        if step == 4070306:
            require(not graph["precedes"] and len(calls) == 2, "文玩店并行入口变化")
        for cue in task_city(index, step)[0]["calls"]:
            if interaction := cue.get("interaction"):
                (opening,) = interaction["opening"]["calls"]
                (main,) = cue["calls"]
                require(
                    positions[opening] < positions[main] and cue["script_exit"]["callback"] == "OnFinishChat",
                    "跟随开场或对话回调变化",
                )
                facts[opening]["conditional_opening"] = dict(
                    step=step, graph=graph_id, node=interaction["opening"]["node"]
                )
                facts[main]["interaction"] = {k: interaction[k] for k in ("npc", "interact", "call")}


def _levels(index, report, positions, facts):
    events = []
    boundaries = {}
    for key in report["order"]:
        for link in index.steps[key].get("legacy", ()):
            for battle in linked_battles(index, link):
                state(index.steps[key], "completion", battle.mission)
                events.append(battle.event)
                proof = dict(
                    step=key,
                    event=battle.event,
                    mission=battle.mission,
                    condition=link["condition"],
                )
                previous = -1
                for stage in battle.trace(index.legacy)["stages"]:
                    last = previous
                    calls = {c["node"]: [f"perform:{n}" for n in c["ids"]] for c in stage["calls"]}
                    for cue in stage["calls"]:
                        node = cue["node"]
                        refs = [t for t in calls[node] if index.media[t]["lines"]]
                        prior = [
                            t for c in stage["calls"] if node in c.get("before", ()) for t in calls[c["node"]]
                        ]
                        start = max([previous, *(positions[t] for t in prior if t in positions)])
                        for token in refs:
                            require(positions[token] > start, "战斗区域、调用顺序或回调相反")
                            start = positions[token]
                            facts[token]["battle"] = dict(
                                **proof,
                                area=stage["area"],
                                node=node,
                                after=prior,
                                triggers=cue.get("triggers", []),
                            )
                            last = max(last, start)
                    boundaries[battle.event, stage["area"]] = (
                        previous,
                        [t for t in battle.after if t in positions],
                    )
                    previous = last
                for token in battle.after:
                    require(positions[token] > previous, "战后演出顺序不符")
                    previous = positions[token]
                    facts[token]["after_battle"] = proof
    require(
        events == [10106001, 5040605, 10106002, 10106003, 5040606],
        "尾音委托或战斗顺序变化",
    )
    field = list(task_dialogue(index, report["order"]))
    require(len(field) == len({c["media"] for c in field}) == 60, "关卡行进对白变化")
    for call in field:
        token = call["media"]
        lower, post = boundaries[call["event"], call["area"]]
        require(
            token in positions
            and lower < positions[token]
            and all(positions[token] < positions[t] for t in post)
            and all(
                positions[t] < positions[token]
                for previous in call["after"]
                for t in previous["tokens"]
                if t in positions
            ),
            "行进对白与关卡前置回调冲突",
        )
        facts[token]["field"] = {k: call[k] for k in ("step", "event", "area", "node", "after", "triggers")}
    return events


def _transitions(index, rows, facts):
    for token, alias in _ALIASES.items():
        for side in "FM":
            primary, alternate = (reading(index.media[t], rows, side) for t in (token, alias))
            require(
                len(primary) == len(alternate) == 2
                and all(
                    a["line_type"] == b["line_type"] == "narration" and a["text"] == b["text"]
                    for a, b in zip(primary, alternate, strict=True)
                ),
                "仓库转场异稿内容不同",
            )
        facts[token]["same_text"] = alias
    for n, name in (
        (807013023, "EnterHollowQuest"),
        (807013031, "EnterHallGame"),
        (807013029, "EnterMainQuest"),
    ):
        token = f"perform:{n}"
        choice = scene(index, rows, token)
        decisions(choice, name, confirm=False)
        facts[token]["choice"] = name
    game = index.media["perform:807033004"]
    for side in "FM":
        (action,) = actions_for(game, side, rows)
        script = game["dialogue"][game["assets"][side]]
        require(
            action["kind"] == "game"
            and action["npc"] == 600703010
            and action["game"] == 1001073
            and action["writes"] == [dict(at=[4, 0], value=1), dict(at=[5, 0], value=0)]
            and script["sections"][3][6] == {"ui": [[4, 0], [5, 0]]}
            and script["city_marks"] == [[4, 1, "hide", 600703010], [4, 1, "show", 600703018]],
            "修理成功时的对象切换变更",
        )
    token = "perform:807033005"
    point = "Main_Chapter070_FortuneSquare_PlayerPos_DLC_B040_InDialog_1"
    facts[token]["success_context"] = dict(game=1001073, at=all_paths(index, token, "position", point))


def checked_sequence(index, corpus):
    """Prove compatibility with the published reading. Never turn this list into call edges."""
    report = index.diagnostics["epilogue_route"]
    windows = list(_sections(index, report))
    tokens = sequence_media(windows)
    positions = {token: i for i, token in enumerate(tokens)}
    require(
        len(positions) == len(tokens) and positions.keys().isdisjoint(_ALIASES.values()),
        "顺读有重复演出",
    )
    facts = defaultdict(dict)
    _replays(index, positions, facts)
    _city(index, report, positions, facts)
    events = _levels(index, report, positions, facts)
    _transitions(index, corpus, facts)
    for token in tokens:
        if token not in facts:
            facts[token]["walkthrough_only"] = True
    (extra,) = (g for g in report["graphs"] if g["task"] == 4070206)
    require(
        [v["media"] for v in extra["calls"]] == ["ongoing:110701044", "ongoing:110701018"]
        and extra["precedes"] == [[38, 18]]
        and "ongoing:110701044" not in positions
        and index.steps[4070305]["city_targets"] == index.steps[4070304]["city_targets"] == [600703010],
        "独立任务记录或共用对白改变",
    )
    digest = reviewed_digest(index, corpus, [*tokens, *_ALIASES.values(), "ongoing:110701044"])
    require(digest == _REVIEW_TEXT, "整章原文变化，需重新核对阅读顺序")
    result = dict(context_only=True, text_sha256=digest, windows=windows, battles=events)
    if "graph_actors" in index.diagnostics["city_objectives"]:
        support = city_transitions(index, corpus, report)
        support["search"] = search_paths(index)
        support["photo_feedback"] = photo_feedback(index)
        require([c["event"] for c in support["commissions"]] == events, "旅程与关卡顺序冲突")
        result["support"] = support
    return result, dict(facts)


def connect_sequence(index, corpus):
    if not index.diagnostics.get("epilogue_route", {}).get("steps"):
        return
    try:
        report, _ = checked_sequence(index, corpus)
    except (KeyError, TypeError, IndexError, ValueError, StopIteration) as exc:
        report = dict(status="unavailable", reason=str(exc) or type(exc).__name__)
    index.diagnostics["epilogue_sequence"] = report


def verify_sequence(index, corpus):
    report = index.diagnostics.get("epilogue_sequence", {})
    if not report or report.get("status") == "unavailable":
        return {}
    try:
        expected, facts = checked_sequence(index, corpus)
    except (KeyError, TypeError, IndexError, ValueError, StopIteration) as exc:
        raise ValueError(f"尾音整章顺读证据不完整 {exc}") from exc
    require(expected == report, "整章阅读顺序与核对结果不符")
    return facts
