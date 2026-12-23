"""Verify joins after serialization, even if a consumer never opens a preview."""

from __future__ import annotations

from collections import defaultdict

from ..sources.city_modes import check_modes
from ..sources.city_objectives import check_objectives
from ..sources.city_photos import check_photos
from ..sources.city_progress import check_progress
from ..sources.city_rewards import check_rewards
from ..sources.city_tutorials import check_tutorials
from ..sources.partner_visits import check_visits, memory_tokens
from ..sources.playback_tables import (
    Condition,
    GameplayTables,
    Performance,
    consecutive_tips,
)
from ..sources.season_access import check_season_access
from ..sources.season_conditions import check_season_conditions
from ..sources.season_detours import check_detours
from ..sources.season_tasks import check_season
from ..story.model import SceneKey
from ..story.quests import QuestGraph
from ..textmap import TextMap
from .ambient import validate_bubble
from .audit import chapter_reports
from .branch_staging import check_staging
from .catalog import memberships, ordered_groups
from .chat_timelines import check_chat_timelines
from .city import trace_city
from .city_effects import check_interfaces
from .city_games import interaction_calls
from .city_navigation import check_navigation
from .city_resume import check_resume
from .condition_sources import check_condition_sources
from .dialogue import rescue_calls, validate_dialogue
from .epilogue_route import verify_epilogue
from .epilogue_sequence import verify_sequence
from .evidence import Evidence, _referenced_media
from .flow import _EVENTS, _FLOW_INPUT, _OPAQUE, _SWITCHES, member_routes, path_route
from .legacy import legacy_tokens, mission_links
from .legacy_city import verify_locations
from .legacy_journey import check_journey, milestones
from .levels import level_owners, verify_level
from .loading import check_loading
from .movie_cast import movie_speakers
from .movies import movie_sources, project_movie
from .older_catalog import catalog_chapter, check_speakers
from .parallel import check_parallel
from .recovery import check_recovered
from .relations import Transitions, condition, flow_id
from .rescue_city import check_rescue_city
from .rescue_excerpts import check_excerpts
from .rescue_gal import check_rescue_dialogues
from .result_pins import check_binding
from .script import Action, Pin
from .script_notes import check_notes
from .signals import signal_links
from .special_catalog import catalog_counts, check_special
from .special_scope import tape_folders
from .stages import direct_continuations, upstream_states
from .storage import counts
from .suite_defaults import check_suite_defaults
from .targets import CALL_FIELDS, LineIndex, action_targets, unreferenced_lines
from .voice import route_projections


def _check_node(node: dict, *, local: dict | None = None) -> None:
    # Reconstruct only literal arguments. A connected pin with no proven
    # parameter must still be unresolved, regardless of its default value.
    kind = node["kind"]
    pins = []
    for position, (name, value) in enumerate(node.get("inputs", {}).items(), 1):
        link = 0
        if isinstance(value, dict) and "from_pin" in value:
            link = value["from_pin"] if "parameter" not in value else 0
            if (
                local
                and local["field"] == name
                and local["variable"] == value.get("variable")
                and value.get("default") == local["value"]
            ):
                link, value = 0, local["value"]
            else:
                value = value.get("parameter")
        pins.append(Pin(position, name, link, value))
    action = Action(node["id"], kind, tuple(pins))
    if kind in CALL_FIELDS:
        tokens, error = action_targets(action)
        if (node.get("calls"), node.get("unresolved")) != (tokens, error):
            raise ValueError(f"演出与节点 {action.id} 的参数不符")
    elif kind in {"SubGraphNode", "StartParallelGraph"} and "nested" in node:
        child = node["nested"]
        witness = child["witness"]
        if not witness["nodes"] or len(witness["edges"]) + 1 != len(witness["nodes"]):
            raise ValueError("子图路径无效")
        if kind == "StartParallelGraph":
            switch = child["switch"]
            _check_node(switch)
            if (
                child["parallel_target"] != switch["to_suite"]
                or action.literal("SwitchSuite") != child["parallel_target"]
                or witness["nodes"][-1] != switch["id"]
                or "calls" in node
            ):
                raise ValueError("并行图目标与调用参数不符")
        else:
            actions = {n["id"]: n for n in child["actions"]}
            for call in actions.values():
                if call["kind"] not in CALL_FIELDS:
                    raise ValueError("子图中出现无效的演出节点")
                _check_node(call)
                for pin in call["inputs"].values():
                    if (
                        isinstance(pin, dict)
                        and "parameter" in pin
                        and action.literal(pin["variable"]) != pin["parameter"]
                    ):
                        raise ValueError("子图参数没有调用者依据")
            expected = [t for nid in witness["nodes"] if nid in actions for t in actions[nid]["calls"]]
            if not expected or node["calls"] != expected or child["calls"] != expected:
                raise ValueError("子图演出不符")
    elif "calls" in node:
        raise ValueError(f"非演出节点 {action.id} 存在演出引用")
    target = action.literal("SuiteIndex") if kind in _SWITCHES else None
    if type(target) is not int or target <= 0:
        target = None
    if node.get("to_suite") != target:
        raise ValueError(f"状态切换与节点 {action.id} 的参数不符")
    variable = None
    if kind == "WriteGroupStateNode" and action.literal("Key") == "Quest_DefaultVar":
        variable = action.literal("Value")
    if node.get("to_variable") != (variable if type(variable) is int else None):
        raise ValueError(f"变量写入与节点 {action.id} 的参数不符")


def _check_flow(flow: dict) -> None:
    if "parallel" in flow:
        check_parallel(flow)
        return
    if "city_graph" in flow:
        if flow != trace_city(flow["city_graph"], flow["city"]):
            raise ValueError(f"旧主城脚本 {flow['id']} 的参数或连线与路径不符")
        return
    nodes = {n["id"]: n for n in flow["nodes"]}
    if flow_id(flow) != flow["id"] or len(nodes) != len(flow["nodes"]):
        raise ValueError("脚本作用域或节点 ID 无效")
    if flow["suite"] and flow["suite"] not in flow["declared_suites"]:
        raise ValueError("脚本未绑定到已声明的组状态")
    check_navigation(flow)
    check_suite_defaults(flow)
    for node in (*flow["nodes"], *flow["unplaced"]):
        if "navigation" in node and node["id"] not in nodes:
            raise ValueError("未到达的节点不能提供主城触发证据")
        if ("local_suite" in node or "local_member" in node) and node["id"] not in nodes:
            raise ValueError("未到达的节点不能提供局部状态证据")
        _check_node(node, local=node.get("local_suite") or node.get("navigation", {}).get("local"))
        if "dialogue_result" in node:
            check_binding(node, nodes)
    ports = {}
    inputs = {}
    reached = set()
    callbacks = {}
    setup = []
    if "member_activation" in flow:
        activation = flow["member_activation"]
        callbacks = member_routes(nodes, flow["group"], activation)
        if not callbacks or flow["truncated"] or flow["has_extensions"]:
            raise ValueError(f"脚本 {flow['id']} 缺少成对的交互对象激活依据")
        setup = activation["paths"]
    for path in (*flow["paths"], *setup):
        keys = path["nodes"]
        if (
            not keys
            or len(keys) != len(set(keys))
            or len(keys) != len(path["edges"]) + 1
            or not _EVENTS.fullmatch(nodes[keys[0]]["kind"])
            or path["opaque"] != [key for key in keys if nodes[key]["kind"] in _OPAQUE]
        ):
            raise ValueError(f"脚本 {flow['id']} 的事件路径无效")
        reached.update(keys)
        if path.get("route") != path_route(nodes, path, callbacks):
            raise ValueError(f"脚本 {flow['id']} 的主角条件不符")
        for source, target, edge in zip(keys[:-1], keys[1:], path["edges"], strict=True):
            port, name, pin, field = edge
            signature = source, name, target, pin, field
            if (
                not _FLOW_INPUT.fullmatch(field)
                or ports.setdefault(port, signature) != signature
                or inputs.setdefault(pin, (target, field)) != (target, field)
            ):
                raise ValueError(f"脚本 {flow['id']} 的引脚引用矛盾")
    if reached != nodes.keys() or any(n["id"] in reached for n in flow["unplaced"]):
        raise ValueError(f"脚本 {flow['id']} 的可达节点与路径不符")
    for binding in flow["member_bindings"]:
        if (
            binding["argument"] not in CALL_FIELDS[binding["call"]]
            or not binding["paths"]
            or not binding["view"]
            or not binding["variable"]
        ):
            raise ValueError("场景成员没有演出依据")
        for path in binding["paths"]:
            if (
                not _EVENTS.fullmatch(path["event"])
                or path["nodes"][-1] != binding["node"]
                or len(path["nodes"]) != len(path["edges"]) + 1
            ):
                raise ValueError("场景成员的事件路径无效")


def _check_steps(index: Evidence, graph: QuestGraph) -> None:
    positions = {q.id: (chain[0].id, i) for chain in graph.chains() for i, q in enumerate(chain)}
    declared = {(f["group"], s) for f in index.flows.values() for s in f["declared_suites"]}
    transitions = Transitions.build(list(index.flows.values()), declared)
    upstream = upstream_states(index.steps, index.flows, transitions)
    continuations = direct_continuations(index.steps, index.flows)
    tables = GameplayTables()
    owners = set()
    parent_resources = {}
    journey = defaultdict(list)
    for node in index.journey.values():
        for parent in node["quests"]:
            journey[parent].append(node["id"])
    for key, step in index.steps.items():
        if positions.get(key) != (step["chain"], step["offset"]):
            raise ValueError(f"步骤 {key} 的顺序与任务图不符")
        quest = graph.nodes[key]
        if step.get("open_start") != (quest.previous == ()) or step.get("open_end") != (quest.following == ()):
            raise ValueError(f"步骤 {key} 的任务链边界不符")
        groups = step["resource_groups"]
        if parent_resources.setdefault(step["parent"], groups) != groups:
            raise ValueError(f"步骤 {key} 的父任务资源组不一致")
        if step.get("upstream", []) != upstream.get(key, []):
            raise ValueError(f"步骤 {key} 的上游状态与切换路径不符")
        if step.get("from_previous") != continuations.get(key):
            raise ValueError(f"步骤 {key} 的入口与前一步完成状态不符")
        if set(step["journey_nodes"]) != set(journey[step["parent"]]):
            raise ValueError(f"步骤 {key} 的旅程节点不符")
        for child in step["subquests"]:
            if child["id"] not in index.steps or child["id"] in owners or child["id"] == key:
                raise ValueError(f"步骤 {key} 的子任务引用无效")
            owners.add(child["id"])
        if step["phase_events"] != transitions.phases.get(key, []):
            raise ValueError(f"步骤 {key} 的任务阶段引用不符")
        if step["city_events"] != transitions.city.get(key, []):
            raise ValueError(f"步骤 {key} 的主城脚本引用不符")
        if "city_path" in step:
            path = step["city_path"]
            if (
                tuple(path["previous"]) != quest.previous
                or tuple(path["next"]) != quest.following
                or not isinstance(path["label_key"], str)
            ):
                raise ValueError(f"步骤 {key} 的主城分支与原任务图不符")
        if "city_targets" in step:
            targets = step["city_targets"]
            if (
                not step["parent"]
                or not isinstance(targets, list)
                or any(type(t) is not int or t < 0 for t in targets)
            ):
                raise ValueError(f"步骤 {key} 的主城引导对象无效")
            objective = index.legacy.get(f"objective:{key}")
            if objective and objective["targets"] != targets:
                raise ValueError(f"步骤 {key} 的主城引导对象与任务目标不一致")
        if "big_scene" in step:
            scene = step["big_scene"]
            if (
                any(type(g) is not int or g <= 0 for g in scene["groups"])
                or any(type(g) is not int or g <= 0 or type(m) is not int or m < 0 for g, m in scene["markers"])
                or ("unparsed" in scene and (scene["markers"] or not isinstance(scene["unparsed"], str)))
            ):
                raise ValueError(f"步骤 {key} 的场景组或目标对象无效")
        for field in ("activation", "completion"):
            condition_row = step[field]
            for term in condition_row["terms"]:
                if "kind" in term:
                    value = Condition(term["kind"], term["arguments"])
                    if tables.conditions.setdefault(term["id"], value) != value:
                        raise ValueError(f"条件 {term['id']} 存在多种定义")
            expected = condition(condition_row["expression"], tables)
            if field == "completion":
                for term in expected["terms"]:
                    if "suite" in term:
                        term["incoming"] = transitions.incoming.get((term["group"], term["suite"]), [])
                    elif "variable" in term:
                        term["incoming"] = transitions.writes.get((term["group"], term["variable"]), [])
            if expected != condition_row:
                raise ValueError(f"步骤 {key} 的条件或入站路径不符")
    check_journey(index, tables)
    check_interfaces(index, tables)


def _check_lines(index: Evidence, lines: LineIndex, story: list[dict], supplement: list[dict], registrations=()) -> None:
    tokens = _referenced_media(list(index.flows.values()), list(index.episodes.values()))
    tokens.update(legacy_tokens(index.legacy))
    tokens.update(memory_tokens(index.steps.values()))
    if tokens != {k for k, m in index.media.items() if "registry_only" not in m}:
        raise ValueError("剧本或回放中的资源与演出索引不符")
    missing = unreferenced_lines(story, index.media)
    bound_lines = {line for t in tokens for line in index.media[t]["lines"]}
    sources = movie_sources(story, supplement)
    tables = GameplayTables()
    text = TextMap({}, "CHS")
    folders = tape_folders(index)
    check_notes(index, lines.sources)
    if catalog_counts(index) != index.diagnostics.get("special_catalog", {}).get("tapes", {}):
        raise ValueError("独家视界补读统计不符")
    for token, media in index.media.items():
        category, key = token.split(":", 1)
        if token not in tokens and (
            media.get("registry_only") is not True
            or category not in {"perform", "ongoing"}
            or "catalog_chapter" not in media
            and "special_tape" not in media
            and token not in registrations
            and missing.isdisjoint(media["lines"])
        ):
            raise ValueError(f"仅登记的演出 {token} 没有关联未定位的主线行")
        if "type_id" in media and category == "perform":
            tables.perform[int(key)] = Performance(
                media["type_id"], media["assets"]["M"], media["assets"]["F"], media["title_key"]
            )
        if "source_keys" in media and category == "ongoing":
            tables.ongoing[int(key)] = media["source_keys"]
        if "tip_positions" in media:
            if category != "ongoing" or not consecutive_tips(media["tip_positions"], media["source_keys"]):
                raise ValueError(f"行进对白组内序号无效 {token}")
        expected = lines.resolve(token, tables, text)
        if "catalog_chapter" in media and (
            not index.legacy
            or token in tokens
            or not media["catalog_chapter"]
            or media["catalog_chapter"] != catalog_chapter(expected)
            or bound_lines.issuperset(expected["lines"])
        ):
            raise ValueError(f"旧版补充目录的资源与章节不符 {token}")
        bound = {r["line_id"]: r for p in media.get("assets", {}).values() for r in lines.assets.get(p, ())}
        check_special(index, media, expected, lines, bound, folders)
        if "dialogue" in media or "bubble" in media or "catalog_speakers" in media:
            check_speakers(media, bound)
            if "bubble" in media:
                validate_bubble(media, bound)
            if "dialogue" in media:
                validate_dialogue(media, bound)
        if "movie" in media:
            if expected["kind"] != "Video":
                raise ValueError(f"非动画资源引用了字幕时间轴 {token}")
            project_movie(expected, media["movie"], sources, index.diagnostics["movies"]["sources"])
            if "movie" in expected and (
                labels := movie_speakers(expected, index.diagnostics["movies"].get("cast", {}))
            ):
                expected["movie_speakers"] = labels
        fields = (
            "kind",
            "status",
            "binding",
            "scenes",
            "legacy_scenes",
            "legacy_lines",
            "lines",
            "movie_lines",
            "movie_speakers",
            "movie",
        )
        if any(media.get(k) != expected.get(k) for k in fields):
            raise ValueError(f"演出 {token} 与正文或资源引用不符")


def _check_legacy(index: Evidence, graph: QuestGraph) -> None:
    legacy = index.legacy
    sources = index.diagnostics.get("legacy", {}).get("levels", {}).get("sources", {})
    levels = {v["level"]: v["asset"] for k, v in legacy.items() if k.startswith("battle:")}
    owners = level_owners(legacy)
    status = index.diagnostics.get("legacy", {})
    version = status.get("listed_states", 0)
    children = status.get("subquest_states", 0)
    if any(type(v) is not int or v not in (0, 1) for v in (version, children)):
        raise ValueError("旧版委托条件版本无效")
    expected = mission_links(
        index.steps, index.episodes, legacy, listed_states=bool(version), subquest_states=bool(children)
    )
    if expected != {k: s["legacy"] for k, s in index.steps.items() if "legacy" in s}:
        raise ValueError("旧版委托与步骤条件或回放战斗不符")
    if milestones(index, graph) != {k: v["milestone"] for k, v in index.journey.items() if "milestone" in v}:
        raise ValueError("旅程节点与任务入口、名称或条件不符")
    groups = set()
    for key, row in legacy.items():
        kind, raw = key.split(":", 1)
        number = int(raw)
        valid = row["id"] == key and number > 0 and str(number) == raw
        if kind == "battle":
            valid &= row["level"] > 0 and row["asset"].startswith("Level/") and row["asset"].endswith(".asset")
            valid &= levels[row["level"]] == row["asset"]
            if row["asset"] in sources:
                valid &= f"level:{row['level']}" in legacy
            valid &= all(type(t) is int and t > 0 for field in ("before", "after") for t in row[field])
        elif kind == "level":
            valid &= number in levels
            if valid:
                verify_level(row, levels[number], sources, owners[number])
        elif kind == "mission":
            valid &= number in graph.nodes and bool(row["groups"] or row["board"])
            for pos, group in enumerate(row["groups"], 1):
                valid &= (
                    group["stage"] == pos and group["id"] not in groups and f"battle:{group['event']}" in legacy
                )
                groups.add(group["id"])
            for board in row["board"]:
                valid &= (
                    bool(board["hooks"])
                    and board["hooks"] == sorted(set(board["hooks"]))
                    and f"battle:{board['event']}" in legacy
                )
        elif kind == "mapping":
            target = row["mission"]
            valid &= (
                number in graph.nodes
                and target in graph.nodes
                and target != number
                and f"mission:{number}" not in legacy
                and f"mission:{target}" in legacy
            )
            if valid:
                left, right = graph.nodes[number], graph.nodes[target]
                valid &= bool(
                    row["client"]
                    and row["client"] == legacy[f"mission:{target}"]["client"]
                    and left.name_key
                    and left.description_key
                    and (left.name_key, left.description_key) == (right.name_key, right.description_key)
                )
        elif kind == "city":
            valid &= (
                number in graph.nodes
                and bool(row["missions"])
                and ("incomplete" not in row or row["incomplete"] is True)
                and all(f"mission:{n}" in legacy for n in row["missions"])
            )
        elif kind == "mention":
            slots = [s for s, _ in row["fields"]]
            valid &= (
                number in index.steps
                and bool(index.steps[number]["parent"])
                and bool(slots)
                and slots == sorted(set(slots))
                and all(
                    type(s) is int and 19 <= s <= 22 and type(m) is int and f"mission:{m}" in legacy
                    for s, m in row["fields"]
                )
            )
        elif kind == "objective":
            condition = index.steps[number]["completion"]
            targets = row["targets"]
            valid &= (
                condition["logic"] == "single"
                and condition["terms"][0].get("kind") == 3006
                and condition["terms"][0].get("arguments") == ""
                and condition["terms"][0]["id"] == row["condition"]
                and type(row["count"]) is int
                and row["count"] > 1
                and row["count"] == len(targets) == len(set(targets))
                and all(
                    type(n) is int and number in legacy.get(f"object:{n}", {}).get("owners", ()) for n in targets
                )
            )
        elif kind in ("object", "transition"):
            valid &= isinstance(row["position"], str) and bool(row["position"])
            if kind == "object":
                valid &= (
                    bool(row["owners"])
                    and row["owners"] == sorted(set(row["owners"]))
                    and all(type(owner) is int and owner > 0 for owner in row["owners"])
                )
                if "sole" in row or "alternate" in row:
                    valid &= (
                        row["position"].endswith("_StoreNPC_BedMale")
                        and row.get("alternate") == row["position"].removesuffix("Male") + "Female"
                        and bool(row.get("sole"))
                        and row["sole"] == sorted(set(row["sole"]))
                        and all(type(k) is int and k in row["owners"] for k in row["sole"])
                    )
        elif kind == "archive":
            valid &= (
                number in graph.nodes
                and len(row["variants"]) == 3
                and all(f"battle:{n}" in legacy for n in row["variants"])
            )
        elif kind == "procedure":
            valid &= all(f"procedure:{n}" in legacy for n in row["next"])
            if row["kind"] == 1:
                valid &= "archive:" + row["value"] in legacy
        else:
            valid = False
        if not valid:
            raise ValueError(f"旧版剧情引用无效 {key}")


def _check_catalog(index: Evidence, graph: QuestGraph, story: list[dict]) -> None:
    links = {s: v for s, v in memberships(index).items() if v.episode in graph.nodes}
    scenes = {}
    acts = defaultdict(int)
    for number, row in enumerate(story, 1):
        key = SceneKey.from_record(row)
        if key not in scenes:
            acts[key.chapter] += 1
            scenes[key] = acts[key.chapter]
        if row["order"] != number or row["scene_act"] != scenes[key]:
            raise ValueError(f"场景 {key} 的目录位置无效")
        if row.get("quest_source") == "archive_file_quest":
            if key not in links or row["quest_id"] != links[key].episode:
                raise ValueError(f"场景 {key} 缺少回放归属依据")
    for group in ordered_groups(links):
        positions = [scenes[s] for s in group]
        if positions != sorted(positions):
            raise ValueError(f"回放 {links[group[0]].episode} 的场景顺序不符")


def verify_playback(
    index: Evidence, graph: QuestGraph, story: list[dict], supplement: list[dict], extra: list[dict], summary: dict
) -> None:
    for flow in index.flows.values():
        _check_flow(flow)
        if "city_graph" in flow:
            spec = flow["city_graph"]
            sources = index.diagnostics["city_graphs"]["sources"]
            if spec["path"] not in sources or (spec["template"] and spec["template"] not in sources):
                raise ValueError(f"旧主城脚本 {flow['id']} 缺少资源出处")
        if flow.get("signal_links", []) != signal_links(flow, index.media):
            raise ValueError(f"脚本 {flow['id']} 的时间轴回调引用不符")
    _check_steps(index, graph)
    check_condition_sources(index)
    check_progress(index)
    check_visits(index)
    check_photos(index)
    check_modes(index)
    check_season(index, graph)
    check_season_conditions(index)
    check_detours(index)
    check_season_access(index)
    check_tutorials(index)
    check_rewards(index)
    check_resume(index)
    _check_legacy(index, graph)
    check_recovered(index.media, index.diagnostics, extra)
    rescue_city = check_rescue_city(index, extra) | check_excerpts(index, extra)
    rescued = {
        r["recovered_from"] for r in extra if "recovered_from" in r and r["source_key"].startswith("TGS_Chat")
    }
    if rescued and not rescued <= rescue_calls(index) | rescue_city:
        raise ValueError("搜救对白缺少已核验的关卡交互或主城场景依据")
    games = {
        r["recovered_from"]
        for r in extra
        if "recovered_from" in r and r["source_key"].startswith("PasserBy_Chat_")
    }
    if games and not games <= interaction_calls(index):
        raise ValueError("小游戏对白缺少场景物件的交互调用")
    registrations = rescue_city | check_rescue_dialogues(index, extra)
    _check_lines(index, LineIndex.build(story, supplement, extra), story, supplement, registrations)
    check_loading(index, story)
    check_chat_timelines(index)
    verify_locations(index, story, extra)
    check_objectives(index)
    check_staging(index, story=story)
    if {"epilogue_route", "epilogue_sequence"} & index.diagnostics.keys() or any(
        "city_reading" in s for s in index.steps.values()
    ):
        corpus = {r["line_id"]: r for source in (story, supplement, extra) for r in source}
        verify_epilogue(index, corpus)
        verify_sequence(index, corpus)
    for token, routes in route_projections(index, story, extra):
        if index.media[token].get("line_routes", {}) != routes:
            raise ValueError(f"演出 {token} 的分轨与原文不符")
    _check_catalog(index, graph, story)
    if counts(index) != summary["counts"]:
        raise ValueError("播放索引覆盖统计与清单不符")
    if "chapters" in summary and chapter_reports(index, story) != summary["chapters"]:
        raise ValueError("章节任务链、覆盖或回放对照与清单不符")
