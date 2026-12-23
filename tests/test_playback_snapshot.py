"""Optional regression samples against a real 3.4.0 package, kept out of source control."""

import os
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.audit_playback import _call_sites, _detour_counts, _runtime_evidence
from scripts.branch_messages import branch_messages
from zzz_story.playback import preview as player
from zzz_story.playback.archive import tape_groups
from zzz_story.playback.audit import replay_calls
from zzz_story.playback.branch_access import object_progress
from zzz_story.playback.branch_detours import (
    ROUTES,
    cargo_location,
    detour_path,
    detour_progress,
    linked_objective,
    menu_location,
    related_entries,
)
from zzz_story.playback.branch_outpost import (
    DEFENSE,
    INDEPENDENT,
    PATROL,
    outpost_order,
    outpost_sources,
)
from zzz_story.playback.branch_scenes import family_sources, query_family
from zzz_story.playback.branch_staging import check_staging
from zzz_story.playback.branch_view import preview_progress, unassigned_page
from zzz_story.playback.city_goals import objective_context
from zzz_story.playback.city_view import city_chats
from zzz_story.playback.condition_audit import condition_gap_reason, path_proofs
from zzz_story.playback.detour_scenes import (
    comparison_location,
    detour_dialogue,
    detour_sources,
)
from zzz_story.playback.epilogue_route import verify_epilogue
from zzz_story.playback.epilogue_sequence import (
    sequence_location,
    sequence_sources,
    verify_sequence,
)
from zzz_story.playback.legacy import battle, linked_battles, opening_episodes
from zzz_story.playback.legacy_letters import (
    letter_context,
    promotion_notice,
    reviewed_group,
    thread_order,
)
from zzz_story.playback.legacy_order import (
    archive_matches,
    between_entries,
    compare_pairs,
)
from zzz_story.playback.level_macros import macro_call
from zzz_story.playback.line_context import (
    city_predecessors,
    city_prerequisite,
    occurrences,
    prerequisite,
)
from zzz_story.playback.message_threads import MESSAGES
from zzz_story.playback.outcomes import continuation_notes
from zzz_story.playback.partner_visit_view import related_visit, visit_alternatives
from zzz_story.playback.plan import chapter_plan
from zzz_story.playback.presentation import passages
from zzz_story.playback.preview import View
from zzz_story.playback.rescue_excerpts import check_excerpts
from zzz_story.playback.rescue_gal import check_rescue_dialogues
from zzz_story.playback.special_progress import call_note, parent_gates
from zzz_story.playback.storage import ALL_FILES, read_playback
from zzz_story.playback.voice import reading
from zzz_story.reader import CorpusReader
from zzz_story.sources.city_objectives import check_objectives
from zzz_story.sources.season_conditions import _digest
from zzz_story.sources.season_detours import _sources, check_detours
from zzz_story.story.index import QUEST_INDEX
from zzz_story.story.routes import select_route


@pytest.fixture(scope="module")
def snapshot():
    if not (path := os.environ.get("ZZZ_PLAYBACK_TEST_BUNDLE")):
        pytest.skip("设置 ZZZ_PLAYBACK_TEST_BUNDLE 可复查本机 3.4.0 顺读样本")
    files = ("story.jsonl", "extra.jsonl", "supplement.jsonl")
    reader = CorpusReader(Path(path), *files, *(f"lore/{name}" for name in ALL_FILES.values()))
    assert reader.manifest["source_version"] == "3.4.0"
    index = read_playback(reader.rows, reader.manifest["playback"])
    keys = {
        line
        for token in (1000002, 124000028, 324000002, 324000058, 50800002)
        for line in index.media[f"perform:{token}"]["lines"]
    }
    keys.update(index.media["ongoing:112401001"]["lines"])
    for group in ("rescue_dialogues", "rescue_excerpts"):
        for token in index.diagnostics.get(group, {}).get("media", ()):
            keys.update(index.media[token]["lines"])
    for record in index.diagnostics.get("season_staging", {}).get("records", ()):
        keys.update(index.media[record["media"]]["lines"])
    for ref in index.steps.get(4170214, {}).get("city_clues", ()):
        keys.update(index.media[ref["media"]]["lines"])
    if index.diagnostics.get("epilogue_sequence", {}).get("windows"):
        keys.update(k for t in sequence_sources(index) for k in index.media[t]["lines"])
    if index.diagnostics.get("season_one", {}).get("status") == "checked":
        for root in ROUTES:
            keys.update(k for t in detour_sources(index, [root]) for k in index.media[t]["lines"])
        for entry in (DEFENSE, PATROL):
            keys.update(k for t in outpost_sources(index, quest=entry[0]) for k in index.media[t]["lines"])
    selected = [row for file in files for row in reader.rows(file) if row["line_id"] in keys]
    assert len(selected) == len(keys)
    routes = {s: {r["line_id"]: r for r in select_route(selected, s)} for s in ("M", "F")}
    return index, routes


def test_missing_witness_choices_need_their_own_call_and_game_callback(snapshot):
    index, _ = snapshot
    scripts = index.legacy.get("level:5040502", {}).get("scripts", ())
    for area, source, other, expected in [(504050202, 33, 46, 1000430), (504050203, 14, 20, 1000431)]:
        graph = next((s["graph"] for s in scripts if s["area"] == area), {})
        bindings = {n["id"]: n["macro"] for n in graph.get("nodes", ()) if "macro" in n}
        if not bindings.get(source, {}).get("choice"):
            continue
        binding = bindings[source]
        template = graph["templates"][str(binding["ref"])]
        proof = macro_call(template, binding)
        value = proof["choice"]
        assert value["game"] == expected and value["call"] == 92
        assert bindings[other]["value"] == binding["value"] and not macro_call(template, bindings[other])
        assert value["retry"][-1] in proof["witnesses"][0]["interact"]
        for edge in [[92, "onChatUIClosed", 55], [94, "0", 55], [94, "1", 55], [92, "out", 94]]:
            changed = dict(template, edges=[*template["edges"], edge])
            assert "choice" not in macro_call(changed, binding)
        for fault in ({"key": "wrong"}, {"game": False}):
            changed = dict(binding, choice={**binding["choice"], **fault})
            assert "choice" not in macro_call(template, changed)


def test_guest_conversation_requires_both_casts_and_the_two_branch_reunions(snapshot):
    index, _ = snapshot
    if not index.diagnostics.get("season_one", {}).get("entries"):
        pytest.skip("旧包未提供第一季任务清单")
    pair = ("perform:3010068", "perform:3010069")
    assert all(family_sources(index, quest=k) == pair for k in (10020176, 10020177))
    assert all(family_sources(index, token=t) == pair for t in pair)
    assert not family_sources(index, quest=10020155)
    member = f"lore/{QUEST_INDEX}"
    reader = CorpusReader(Path(os.environ["ZZZ_PLAYBACK_TEST_BUNDLE"]), member, "story.jsonl")
    quests = {r["id"]: r for r in reader.rows(member)}
    assert quests[10020155]["target"] == quests[10020177]["target"]
    ids = {line for t in pair for line in index.media[t]["lines"]}
    rows = [r for r in reader.rows("story.jsonl") if r["line_id"] in ids]
    order = query_family(index, quests, rows, pair)
    assert order["steps"] == [10020176, 10020177] and order["trigger_verified"] is False
    assert order["joins"] == [[1, 1], [2, 0]]
    assert order["roles"]["F"]["tags"] == [201017, 201019]
    assert order["roles"]["M"]["tags"] == [201016, 201018]
    assert not query_family(index, quests | {10020177: quests[10020155]}, rows, pair)
    changed = deepcopy(index.media[pair[1]])
    other = replace(index, media=index.media | {pair[1]: changed})
    # The second reaction in the other perspective no longer rejoins the reply.
    proof = changed["dialogue"][changed["assets"]["M"]]
    proof["sections"][1][2]["options"][1][1] = [2, 1]
    assert not query_family(other, quests, rows, pair)
    wrong = deepcopy(index.steps[10020177])
    other = replace(index, steps=index.steps | {10020177: wrong})
    wrong["city_objective"]["objects"][0]["npc"] = 0
    assert not query_family(other, quests, rows, pair)
    wrong["city_path"]["previous"].append(10020155)
    assert not family_sources(other, quest=10020176)


def test_first_promotion_needs_both_guides_the_same_trial_and_each_sibling(snapshot):
    index, _ = snapshot
    if index.diagnostics.get("season_one", {}).get("status") != "checked":
        pytest.skip("旧包未提供第一季任务清单")
    member = f"lore/{QUEST_INDEX}"
    reader = CorpusReader(Path(os.environ["ZZZ_PLAYBACK_TEST_BUNDLE"]), member, MESSAGES, "story.jsonl")
    quests = {r["id"]: r for r in reader.rows(member)}
    path = [10021193, 10021192, 10021184, 10020243, 10021173, 10021174]
    assert quests[10020147]["target_key"] == quests[10021184]["target_key"]
    tokens = tuple(f"perform:{k}" for k in (30100301, 30100141, 30100302, 30100187))
    assert all(family_sources(index, quest=k) == tokens for k in [*path, 19900101])
    assert all(family_sources(index, token=t) == tokens for t in tokens)
    assert not any(family_sources(index, quest=k) for k in (10020147, 10021183, 10021185))
    assert not family_sources(index, token="perform:30100110")
    keys = {key for t in tokens for key in index.media[t]["lines"]}
    rows = [r for r in reader.rows("story.jsonl") if r["line_id"] in keys]
    order = query_family(index, quests, rows, tokens)
    assert order["steps"] == path and not order["trigger_verified"] and not order["runtime_order_verified"]
    assert order["roles"]["F"]["tags"] == [201011, 201043]
    assert order["roles"]["M"]["tags"] == [201010, 201042]
    assert order["guides"][1]["layouts"] == {54: [2, 3, 4], 1054: [4, 6, 10], 2054: [2, 3, 4]}
    for key, field, edit in (
        (10021184, "city_guide", lambda g: g["gate"].update(step=10020145)),
        (10020243, "completion", lambda g: g["terms"][0].update(state=2)),
        (10021173, "city_objective", lambda g: g["objects"][0].update(npc=0)),
        (10021174, "city_path", lambda g: g.update(next=[10020277])),
    ):
        changed = deepcopy(index.steps[key])
        edit(changed[field])
        assert not query_family(replace(index, steps=index.steps | {key: changed}), quests, rows, tokens)
    changed = deepcopy(index.media[tokens[2]])
    other = replace(index, media=index.media | {tokens[2]: changed})
    proof = changed["dialogue"][changed["assets"]["M"]]
    proof["city_marks"][0][-1] = "Workshop_PlayerPos_Quest10020147"
    assert not query_family(other, quests, rows, tokens)
    proof["city_marks"][0][-1] = order["position"]
    proof["sections"][1][2]["options"][1][1] = [2, 0]
    assert not query_family(other, quests, rows, tokens)
    notice = [r for r in reader.rows(MESSAGES) if r["thread_id"] == "90201"]
    assert len(promotion_notice(notice)) == 19 and not promotion_notice(notice[:-1])
    notice[-1]["sender_ids"] = [10033, 10033]
    assert not promotion_notice(notice)


def test_isolated_private_messages_do_not_bridge_the_checklist_or_replace_speakers(snapshot):
    index, _ = snapshot
    if index.diagnostics.get("season_one", {}).get("status") != "checked":
        pytest.skip("旧包未提供第一季任务清单")
    member = f"lore/{QUEST_INDEX}"
    reader = CorpusReader(Path(os.environ["ZZZ_PLAYBACK_TEST_BUNDLE"]), member, MESSAGES)
    rows = [r for r in reader.rows(MESSAGES) if r.get("thread_id") == "99007"]
    assert thread_order(99007, rows)["route"][0]["sender"] == "薛帕德"
    wrong = deepcopy(rows)
    wrong[0]["sender"] = "「牧羊人」"
    assert not thread_order(99007, wrong)
    wrong = deepcopy(rows)
    wrong[0]["references"][0]["text"] += "？"
    assert not thread_order(99007, wrong)
    assert not thread_order(99007, rows[:5] + rows[6:])
    quests = {r["id"]: r for r in reader.rows(member)}
    for k in (10020175, 4040142, 4040143):
        notes, letter = letter_context(index, quests, reader, k, dialogue=True, detail=True)
        assert notes and letter is None
    assert reviewed_group(index, quests, 4042007) == 1040003
    changed = deepcopy(index.steps[1301010020])
    changed["activation"]["terms"][0]["state"] = 1
    other = replace(index, steps=index.steps | {1301010020: changed})
    assert not reviewed_group(other, quests, 4042007)
    changed = deepcopy(index.steps[10020175])
    changed["city_path"]["previous"] = [10020174]
    other = replace(index, steps=index.steps | {10020175: changed})
    assert not reviewed_group(other, quests, 10020174)


@pytest.fixture(scope="module")
def assignments(snapshot):
    index, _ = snapshot
    if index.diagnostics.get("season_one", {}).get("status") != "checked":
        pytest.skip("旧包未提供第一季任务清单")
    member = f"lore/{QUEST_INDEX}"
    reader = CorpusReader(Path(os.environ["ZZZ_PLAYBACK_TEST_BUNDLE"]), member, MESSAGES)
    quests = {r["id"]: r for r in reader.rows(member)}
    return *snapshot, quests, branch_messages(reader)


def test_independent_assignments_keep_quest_edges_and_each_script_scope_separate(assignments):
    index, routes, quests, _ = assignments
    paths = {k: detour_path(index, quests, parent) for k, (parent, _) in ROUTES.items()}
    assert [len(p) for p in paths.values()] == [3, 6, 14, 7, 3, 4]
    assert paths[225040101][1:3] == [225040102, 225040104]
    records = {k: detour_progress(index, quests, p) for k, p in paths.items()}
    assert [len(r["entrance"]) for r in records.values()] == [2, 2, 3, 3, 1, 3]
    assert records[225050101]["entrance"][1]["promotion"]["quest"] == 19900101
    assert not any(r["runtime_order_verified"] for r in records.values())
    assert records[225040101]["replays"] == [12215101, 12215102, 12215103]
    end = records[225040101]["assessment"]
    assert end["after_main"] == 10021210 and end["after_detour"] is None
    assert len(end["pairs"]) == 10 and len(end["alternatives"]) == 5
    assert len(end["mixed"]) == (3 if index.diagnostics.get("season_access", {}).get("mixed_tasks") else 0)
    assert not any("&" in r["expression"] for r in end["alternatives"])
    assert records[225070101]["checks"][225070103]["previous"] == 225070102
    assert records[225070101]["checks"][225070102]["gate"]["step"] == 10050014
    assert 225070104 not in records[225070101]["checks"]
    level, = records[225060101]["levels"]
    assert [p["area"] for p in level["path"]] == [501010101, 501010102, 501010103]
    assert not level["city_trigger_verified"] and level["completion"] is None
    assert level["optional_completion"]["expression"] == "1191750001|1140140040"
    scenes = {k: detour_dialogue(index, quests, p, routes) for k, p in paths.items()}
    assert [len(r.get("comparisons", [])) for r in scenes.values()] == [2, 1, 6, 0, 2, 1]
    assert not any(c["trigger_verified"] for r in scenes.values() for c in r.get("comparisons", []))
    assert scenes[225050101]["outpost"]["steps"] == paths[225050101]
    assert [r["step"] for r in scenes[225040101]["comparisons"]] == [
        225040101, 225040101, 225040109, 225040113, 225040114, 225040115,
    ]
    assert scenes[225040101]["shared"]["action"]["value"] == 2328
    assert not detour_dialogue(index, quests, paths[225040101], {"F": routes["F"]})
    repair = scenes[225030101]["shared"]
    assert not repair["trigger_verified"] and repair["routes"]["F"] == repair["routes"]["M"]
    assert [r["value"] for r in repair["routes"]["F"]["writes"]] == [1, 0]
    changed = deepcopy(index.media["perform:30100171"])
    changed["dialogue"][changed["assets"]["M"]]["sections"][0][5]["options"][0][1] = [3, 0]
    broken = replace(index, media=index.media | {changed["id"]: changed})
    assert not detour_dialogue(broken, quests, paths[225030101], routes)["shared"]
    if "season_detours" in index.diagnostics:
        assert [len(r["client"]["menus"]) for r in records.values()] == [0, 0, 5, 3, 0, 1]
        cargo = records[225020101]["client"]["cargo"]
        assert [s["step"] for s in cargo["steps"]] == [1001000201, 1001000202]
        assert cargo["item"]["id"] == 304046 and cargo["battle_event"] == 1000225
        for key in (10010002, 1001000201, 1001000202):
            assert cargo_location(index, quests, quest=key) == (paths[225020101], 225020102)
        for key in (1001000203, 10101007, 1000209, 1000225):
            assert not cargo_location(index, quests, quest=key)
        assert len(records[225060101]["client"]["children"][-1]["listed"][0]["matching"]) == 11
        broken = quests | {1001000202: dict(quests[1001000202], previous=[])}
        assert "cargo" not in detour_progress(index, broken, paths[225020101])["client"]
        assert "cargo" in detour_progress(index, quests, paths[225020101])["client"]
    else:
        assert all("client" not in r for r in records.values())


def test_shared_outpost_tail_ends_at_the_farewell_and_requires_both_readings(assignments, monkeypatch):
    index, routes, quests, _ = assignments
    path = detour_path(index, quests, 2250401)
    for n, k in zip((801013002, 801013003, 801013004), path[-3:], strict=True):
        assert comparison_location(index, quests, f"perform:{n}", routes) == k
    for n in (801013001, 801013005):
        assert not comparison_location(index, quests, f"perform:{n}", routes)
    for row, field, value in (
        (quests[10021208], "target_key", "QuestTarget_10021209"),
        (index.steps[10021209], "city_targets", [102601]),
        (index.steps[10021210]["city_path"], "previous", []),
        (routes["M"]["CH01_Chat_801013003_0004"], "speaker", "卡斯珀"),
    ):
        with monkeypatch.context() as patch:
            patch.setitem(row, field, value)
            assert not comparison_location(index, quests, "perform:801013002", routes)
            assert comparison_location(index, quests, "perform:30100309", routes) == 225040109


def test_crate_replies_are_alternatives_but_both_rally_lines_follow_the_choice(assignments):
    index, routes, quests, _ = assignments
    toy = detour_dialogue(index, quests, detour_path(index, quests, 2250201), routes)
    flower = detour_dialogue(index, quests, detour_path(index, quests, 2250601), routes)
    for side, replies in (("F", [[22, 1], [21, 1]]), ("M", [[7, 0], [8, 0]])):
        assert toy["comparisons"][0]["routes"][side]["alternatives"] == [[2, 1], [6, 1]]
        assert flower["comparisons"][1]["routes"][side]["required"][3:5] == replies
    changed = deepcopy(index.media["perform:30100313"])
    changed["dialogue"][changed["assets"]["F"]]["sections"][23][1]["jump"] = [7, 1]
    broken = replace(index, media=index.media | {changed["id"]: changed})
    assert not comparison_location(broken, quests, changed["id"], routes)


def test_client_links_require_consistent_targets_and_event_references_even_with_a_new_digest(snapshot):
    index, _ = snapshot
    if "season_detours" not in index.diagnostics:
        pytest.skip("旧包没有独立委托的菜单和目标证据")
    report = deepcopy(index.diagnostics["season_detours"])
    broken = replace(index, diagnostics=index.diagnostics | {"season_detours": report})
    toy = next(r for r in report["parents"] if r["parent"] == 2250201)
    cargo = toy["cargo"]
    full = cargo["steps"][0]["events"][0]
    changes = [
        (toy["children"][0], "objects", []), (report["menus"][0], "parent", 123),
        (report["menus"][0], "parent", 2250401), (report["menus"][0], "access", 12),
        (report["menus"][2]["rule"], "expression", "30070025"), (cargo, "battle_event", 1000209),
        (cargo["steps"][0]["events"][0], "parameter", ""), (cargo["steps"][1], "condition", 1001000201),
        (full, "flags", []), (full, "texts", {"AutoEvent1000224_0": "装有音擎的货箱"}),
        (next(r for r in report["operands"] if r[0] == 30070025), 3, 26),
    ]
    if "TeleportConfig" in index.diagnostics["data"]["tables"]:
        menus = {m["reader"]: m for m in report["menus"]}
        desk, zero = menus[2800502], menus[2800402]
        portal = next(t for t in report["interfaces"] if t["source"] == "TeleportConfig" and t["reader"] == 105701)
        changes.extend([
            (desk["portal"], "teleport", 105701), (zero["portal"], "teleport", 1014),
            (desk["locked"], "reader", zero["locked"]["reader"]), (zero, "menus", desk["menus"]),
            (portal, "position", "Zero_PlayerPos_HadalEnter"), (menus[2850502], "menus", []),
        ])
    if "BackflowTask" in index.diagnostics["data"]["tables"]:
        feature = next(r["feature"] for r in report["parents"] if r["parent"] == 2250501)
        changes.extend([
            (feature["journey"], "id", 1010309), (feature, "id", 10089),
            (feature["returning"][0], "target", 1060), (feature["returning"][0], "access", 28005),
            (feature["tips"][0], "objects", [102601]),
        ])
    for row, field, value in changes:
        original = row[field]
        row[field] = value
        with pytest.raises(ValueError, match="摘要"):
            check_detours(broken)
        report["sha256"] = _digest({k: v for k, v in report.items() if k != "sha256"}, _sources(index))
        with pytest.raises(ValueError):
            check_detours(broken)
        row[field] = original
        report["sha256"] = index.diagnostics["season_detours"]["sha256"]
    check_detours(broken)


def test_independent_menu_paths_and_promotion_readers_are_not_playback_edges(assignments, monkeypatch):
    index, _, quests, _ = assignments
    for key in (10020243, 19900101):
        assert [r[0] for r in related_entries(index, quests, key)] == [2250401, 2250501, 2250701]
    assert [r[0] for r in related_entries(index, quests, 10020280)] == [2250201, 2250301]
    assert not list(related_entries(index, quests, 10021139))
    if "season_detours" not in index.diagnostics:
        assert menu_location(index, 27018) is None
        return
    menus = index.diagnostics["season_detours"]["menus"]
    assert [menu_location(index, k)["parent"] for k in (27018, 27019)] == [2250701, 2250401]
    assert not any(menu_location(index, k) for k in (7, 2800502, 1014, 2250501, 100100021, 27018.0))
    if "TeleportConfig" not in index.diagnostics["data"]["tables"]:
        return
    groups = [k for m in menus for k, _ in m.get("menus", ())]
    assert len(groups) == len(set(groups)) == 16
    for k in (11007, 28004, 28134):
        choice = menu_location(index, k)
        assert choice["parent"] == 2250401 and choice["locked"]["source_key"] == "ZeroHollowLockText2"
        assert {t["quest"] for t in choice["portal"]["rule"]["terms"]} == {10021200, 225040106}
    for k in (28005, 28101, 28135):
        choice = menu_location(index, k)
        assert choice["parent"] == 2250501 and choice["locked"]["source_key"] == "ShiyuDefenceLockText2"
        assert {t["quest"] for t in choice["portal"]["rule"]["terms"]} == {10021139, 225050104}
    assert "portal" not in menu_location(index, 28505)
    with monkeypatch.context() as patch:
        patch.setitem(choice, "menus", menu_location(index, 11007)["menus"])
        assert not menu_location(index, 11007)


def test_reverse_lookups_preserve_the_quest_scope_and_both_routes(assignments, tmp_path, monkeypatch):
    index, routes, quests, _ = assignments
    rows = routes["F"] | routes["M"]
    reader = SimpleNamespace(manifest={}, rows=lambda k: {
        player._QUESTS: quests.values(), "story.jsonl": rows.values()
    }.get(k, ()))
    monkeypatch.setattr(player, "CorpusReader", lambda *_: reader)
    monkeypatch.setattr(player, "read_playback", lambda *a, **kw: index)

    def show(**options):
        return player.playback(tmp_path, route="M", evidence=True, **options)

    for item in (10050062, 10050014, 10050063, 10050020):
        assert linked_objective(index, quests, item)[1] == 225070103
    assert "第 13 步，共 14 步" in show(line="CH01_Chat_801013003_0001")
    assert show(media="perform:30100307").count("第 1 步，共 14 步") == 1
    with pytest.raises(ValueError, match="菜单"):
        show(access=2800502)
    if "season_detours" not in index.diagnostics:
        with pytest.raises(ValueError, match="菜单"):
            show(access=28005)
        return
    desk = show(access=28005)
    assert "AccessConfig 28005" in desk and "AccessConfig 28101" not in desk
    assert "第 6 步，共 14 步" in show(quest=122811101)
    assert "第 9 步，共 14 步" in show(quest=122811201) and "未要求打通" in show(quest=122811201)
    assert "途径之一" in show(quest=12240101)
    rally = show(quest=2250601)
    assert "同名旧目标 `10021176`" in rally and "沿用上一步的对象 `201096`" in rally
    if any("mission_refs" in c for p in index.diagnostics["season_detours"]["parents"] for c in p["children"]):
        assert "尚未确认完成《列车枢纽·中心》能否推进剧情" in rally
    with monkeypatch.context() as patch:
        patch.setitem(index.steps[10021176], "city_targets", [201096])
        assert "同名旧目标 `10021176`" not in show(quest=2250601)
    assert "所查空洞目标" in show(quest=1001000202)
    assert not linked_objective(index, quests, 12240111)
    cargo = next(r["cargo"] for r in index.diagnostics["season_detours"]["parents"] if "cargo" in r)
    for event in cargo["steps"][0]["events"]:
        for key, text in event["texts"].items():
            row = dict(family="AutoEvent", scene=str(event["event"]), source_key=key, text=text)
            assert cargo_location(index, quests, source=row)[1] == 225020102
            assert not cargo_location(index, quests, source=dict(row, text="相同文本键，另一段文字"))
            assert not cargo_location(index, quests, source=dict(row, scene="1000225"))


def test_runtime_audit_does_not_promote_scene_or_state_evidence_to_a_direct_call(assignments):
    index, routes, quests, _ = assignments
    detours = {}
    for parent, _ in ROUTES.values():
        path = detour_path(index, quests, parent)
        proof = detour_dialogue(index, quests, path, routes)
        details = _runtime_evidence(index, path, detour_progress(index, quests, path), proof)
        detours[str(parent)] = dict(steps=path, runtime_evidence=details)
    assert _detour_counts(detours) == dict(parents=6, steps=37, direct_script_call=0, dialogue_scene_context=21,
                                           state_or_object_config=15, task_config_only=1)
    audit = {k: v for d in detours.values() for k, v in d["runtime_evidence"].items()}
    assert all(item["runtime_order_verified"] is False for item in audit.values())
    assert all(item["direct_script_calls"] == [] for item in audit.values())
    assert [k for k, item in audit.items() if "recording" in item] == [str(225070100 + n) for n in range(1, 5)]
    assert audit["225040109"]["status"] == "dialogue_scene_context"
    assert audit["225040107"]["status"] == "state_or_object_config"
    assert audit["225050107"]["status"] == "task_config_only"
    assert audit["225050105"]["objects"][0]["interactions"][0]["id"] == 15001103
    assert audit["225070102"]["invitation"] == dict(group=200014, terminal=20001414, meeting=225070103)
    assert audit["225070103"]["check"]["steps"] == [10050014, 10050063, 10050020]
    assert audit["225040110"]["tutorial"] == [[202, 8]]
    assert audit["225060101"]["scene_actions"]["perform:30100312"] == {"item": 4000009, "shown": [0, 5]}
    assert audit["225030103"]["scene_actions"]["perform:30100171"]["writes"] == [
        dict(at=[2, 0], value=1), dict(at=[3, 0], value=0)]
    if "season_detours" in index.diagnostics:
        links = [link for row in audit.values() for link in row.get("interaction_checks", ())]
        assert [(v["previous"], v["step"], v["tag"], v["action"], v["source"]) for v in links] == [
            (225030104, 225030105, 104201, 15001801, "MainCityDefaultObject"),
            (225040105, 225040106, 102101, 15001101, "MainCityObject"),
            (225040111, 225040112, 102202, 15001104, "MainCityDefaultObject"),
            (225050104, 225050105, 102201, 15001103, "MainCityObject"),
        ]
        assert links[-1]["expression"] == "1040141005|1040140215" and links[-1]["slots"] == [1]
        assert audit["225050105"]["shared_check"] == [["PopupWindowConfig", 999140501]]
        assert not audit["225050105"]["state_reads"]
        assert audit["225050104"]["objects"][0]["defaults"][0]["id"] == 15001108
        assert {r["reader"] for r in audit["225060102"]["state_reads"]} >= {1002010, 1002020, 1002030}
        if "mission_refs" in audit["225060102"]:
            assert audit["225060102"]["mission_refs"] == [[19, 12240101], [20, 12240111]]
            assert [m["id"] for m in audit["225060103"]["listed"]] == [12240101]
    path = detours["2250401"]["steps"]
    partial = detour_dialogue(index, quests, path, {"M": routes["M"]})
    unverified = _runtime_evidence(index, path, detour_progress(index, quests, path), partial)
    assert not any(row["scene_context"] or row["scene_actions"] for row in unverified.values())


def test_task_bound_calls_require_unique_owners_and_complete_path_links(assignments, monkeypatch):
    index, *_ = assignments
    step = index.steps[4070206]
    link, = _call_sites(index, 4070206)
    assert link["script"] == "Chapter070_4070206" and link["precedes"] == [[38, 18]]
    assert [n["calls"] for n in link["calls"]] == [["ongoing:110701044"], ["ongoing:110701018"]]
    with monkeypatch.context() as patch:
        patch.setitem(index.flows[link["flow"]]["city"], "quests", [4070206, 4070205])
        assert not list(_call_sites(index, 4070206))
    monkeypatch.setitem(step, "city_events", step["city_events"][:-1])
    assert not list(_call_sites(index, 4070206))


def test_outpost_routes_keep_the_phone_arrival_separate_from_the_old_letter_and_patrol(assignments):
    index, routes, quests, messages = assignments
    old = outpost_sources(index, quest=DEFENSE[0])
    phone = outpost_sources(index, quest=INDEPENDENT[0])
    patrol = outpost_sources(index, quest=PATROL[0])
    assert old[:2] == ("perform:30200008", "perform:3020093")
    assert phone[:2] == ("perform:30100310", "perform:30100311")
    assert patrol == ("perform:30100188", "perform:30100189", "perform:30100190")
    for tokens in (old, phone, patrol):
        order = outpost_order(index, quests, routes, tokens, messages)
        assert order and order["runtime_order_verified"] is False
        assert order["anchors"] and set(order["anchors"]) == set(tokens)
    order = outpost_order(index, quests, routes, old, messages)
    assert order["desk"]["steps"] == [10021139, 10021140, 10021141]
    assert order["desk"]["peers"] == [225050104, 225050105, 225050106]
    assert order["desk"]["check"]["arguments"] == "ID:43"
    assert order["desk"]["arrival"]["transition"] == 10232
    assert [row["at"] for row in order["endings"]["F"]] == [[8, 1], [10, 1]]
    assert order["endings"]["F"] == order["endings"]["M"]
    assert order["letter"]["group"] == 1020004
    changed = deepcopy(index.steps[10021140])
    changed["completion"]["terms"][0]["arguments"] = "ID:44"
    assert outpost_order(replace(index, steps=index.steps | {10021140: changed}), quests, routes, old, {}) is None
    changed = deepcopy(index.media["perform:30100310"])
    changed["dialogue"][changed["assets"]["M"]]["sections"][1][1]["say"] = ["Wrong"]
    assert outpost_order(replace(index, media=index.media | {"perform:30100310": changed}), quests, routes, phone, {}) is None


def test_legacy_objectives_show_real_forks_and_distinguish_the_two_roland_conversations(snapshot):
    index, _ = snapshot
    if not index.diagnostics.get("season_one", {}).get("entries"):
        pytest.skip("旧包未提供第一季任务清单")
    member = f"lore/{QUEST_INDEX}"
    reader = CorpusReader(Path(os.environ["ZZZ_PLAYBACK_TEST_BUNDLE"]), member)
    quests = {r["id"]: r for r in reader.rows(member)}
    view = View(index, quests, "F", False, True, None)
    check_time_context(view)
    assert "和罗兰聊聊 → **在「作战桌」查看任务详情** → 和罗兰聊一聊" in "".join(objective_context(view, 10021140))
    assert "查看牧羊人发来的信息" in "".join(objective_context(view, 10020155))
    assert "向哲打听灰帽衫少女" in "".join(objective_context(view, 10021183))
    assert "主城标签不同" in "".join(objective_context(view, 10021185))
    assert not objective_context(view, 10020279)
    view.side = "M"
    assert "向铃打听灰帽衫少女" in "".join(objective_context(view, 10021183))
    for k in (4025207, 4025208, 4025209):
        note = "".join(objective_context(view, k))
        assert "多个后续目标" in note and "打断安比的沉思”" in note and "父任务未标明" in note and "回家与铃" in note
    result = object_progress(index, quests, set(index.steps))
    if not index.diagnostics.get("season_conditions", {}).get("defaults"):
        assert not result
        return
    assert next(x["next_target"] for x in result[10021139] if x["tag"] == 102201) == 10021140
    assert not any("next_target" in x for x in result[10021141])
    if index.diagnostics.get("season_access", {}).get("mixed_tasks"):
        for k in (10021141, 225050106, 1304505101, 1304505102, 1304505103):
            note = "".join(preview_progress(view, k))
            assert "《深入危局》" in note and "报刊亭" not in note
            assert "确认录像店内士兵的来意 → 前往斯科特哨站与罗兰谈谈 → 了解「危局强袭战」的信息" in note
        assert "《深入危局》" not in "".join(preview_progress(view, 10021139))


def check_time_context(view):
    events = view.index.diagnostics.get("season_conditions", {}).get("time_events", ())
    assert 10020221 not in view.index.steps
    if not events:
        assert not unassigned_page(view, 10020221)
        return
    assert len(events) == 137 and sum(10020221 in e.get("unassigned", ()) for e in events) == 7
    for side, other in (("M", "铃"), ("F", "哲")):
        view.side = side
        page = unassigned_page(view, 10020221)
        assert f"询问{other}，和本联系 → 通过空洞深潜系统寻找打桩机" in page
        assert "没有直接的任务连接" in page and "猫的失物" not in page
        assert "两台机器送去检修" in "".join(preview_progress(view, 10020224))
    assert "两台机器送去检修" not in "".join(preview_progress(view, 10020135))
    for k, label in ((10020177, "两只邦布"), (4025102, "骑士杯")):
        assert label not in "".join(preview_progress(view, k))
        view.detail = True
        assert label in "".join(preview_progress(view, k))
        view.detail = False


def test_whole_quest_replay_order_and_the_independent_entry_caller(snapshot):
    index, _ = snapshot
    member = f"lore/{QUEST_INDEX}"
    reader = CorpusReader(Path(os.environ["ZZZ_PLAYBACK_TEST_BUNDLE"]), member)
    quests = {r["id"]: r for r in reader.rows(member)}
    links = parent_gates(index, quests)
    assert links[40809].steps[-2:] == (4080907, 4080906)
    assert links[40810].episodes == (12210802, 12210803)
    assert not {40932, 41404, 12036101}.intersection(links)
    hits = replay_calls(index)
    assert hits["perform:11100030"].step == 4081054
    assert "perform:11800170" not in hits
    view = View(index, quests, "F", False, True, None, parent_links=links, callers=hits)
    assert "第 5 步" in call_note(view, "perform:11100030")
    assert "《好事发生》" in "\n".join(view.replay_note(12220901))
    text = "\n".join(view.replay_note(12213002, "perform:11500040"))
    assert "《故人新叙》" in text and "**进入空洞**" in text and "完成《温言与安栖》" in text
    assert "和哥哥准备救人" in text
    view.side = "M"
    assert "和铃准备救人" in "\n".join(view.replay_note(12213002, "perform:11500040"))


def test_rescue_dialogues_retained_without_a_caller_and_cannot_swap_answers(snapshot):
    index, routes = snapshot
    tokens = index.diagnostics.get("rescue_dialogues", {}).get("media", ())
    if not tokens:
        assert check_rescue_dialogues(index, []) == set()
        return
    assert tokens == ["perform:1019001", "perform:1019002", "perform:1019004"]
    assert "perform:1019003" not in index.media
    assert all(index.media[t]["registry_only"] for t in tokens)
    additions = [routes["M"][k] for t in tokens for k in index.media[t]["lines"]]
    assert check_rescue_dialogues(index, additions) == set(tokens)
    body = "\n".join(View(index, {}, None, False, False, routes["M"]).dialogue(tokens[1]))
    assert body.index("…除了借钱。") < body.index("好，那先离开空洞。")
    for field in ("speaker", "text"):
        changed = deepcopy(additions)
        changed[1][field] = "错误内容"
        with pytest.raises(ValueError, match="搜救"):
            check_rescue_dialogues(index, changed)
    changed = replace(index, media={t: deepcopy(index.media[t]) for t in tokens})
    script, = changed.media[tokens[1]]["dialogue"].values()
    options = script["sections"][1][4]["options"]
    options[0][1], options[1][1] = options[1][1], options[0][1]
    with pytest.raises(ValueError, match="跳转"):
        check_rescue_dialogues(changed, additions)


def test_rescue_excerpts_use_script_order_and_keep_both_owners(snapshot):
    index, routes = snapshot
    tokens = index.diagnostics.get("rescue_excerpts", {}).get("media", ())
    if not tokens:
        assert check_excerpts(index, []) == set()
        return
    keys = [key for t in tokens for key in index.media[t]["lines"]]
    assert len(tokens) == 8 and len(keys) == 43 and len(set(keys)) == 41
    selected = {k: routes["M"][k] for k in keys}
    assert check_excerpts(index, list(selected.values())) == set(tokens)
    assert sum("recovered_from" in r for r in selected.values()) == 29
    for side in (None, "M", "F"):
        view = View(index, {}, side, False, False, routes[side or "M"])
        for n, person in ((3019014, "助手2号"), (3019035, "主人")):
            body = "\n".join(view.dialogue(f"perform:{n}"))
            assert body.index(person + "有百分") < body.index("把消息匿名发送") < body.index("救援" + person)
            assert body.count("把消息匿名发送") == 1
    for key, field, value in (
        ("TGS_Chat14_01", "recovered_also", []),
        ("TGS_Chat18_01", "speaker", "录像带纸盒里插着一张字条"),
        ("Chat_ChapterTGS_29_02", "speaker", "哲"),
        ("Chat_ChapterTGS_34_01", "selected_variant", "F"),
    ):
        changed = deepcopy(selected)
        changed["EX_" + key][field] = value
        with pytest.raises(ValueError):
            check_excerpts(index, list(changed.values()))
    changed = replace(index, media={t: deepcopy(index.media[t]) for t in tokens})
    scene = changed.media["perform:3019032"]
    script, = scene["dialogue"].values()
    script["sections"][0][-1]["options"][0][1] = [2, 0]
    with pytest.raises(ValueError):
        check_excerpts(changed, list(selected.values()))


def test_snapshot_task_order_and_actual_perform_calls(snapshot):
    index, _ = snapshot
    for chapter in ("Chapter210", "Chapter220", "Chapter230", "Chapter240", "Chapter250"):
        assert len(chapter_plan(index, chapter).tracks) == 1
    track = chapter_plan(index, "Chapter240").tracks[0]
    start = track.index(4240408)
    assert track[start : start + 3] == [4240408, 4240423, 4240409]
    assert any(
        p.first.calls
        == [
            "perform:2124000001",
            "perform:124000027",
            "perform:124000028",
            "perform:124000029",
            "perform:2124000002",
            "perform:524000006",
        ]
        for p in passages(index, 4240504, False, "F")
    )
    assert [p.first.calls for p in passages(index, 4065148, False, "F") if p.first.calls] == [
        [f"ongoing:{n}" for n in range(110651064, 110651068)]
    ]


def test_snapshot_group_callbacks_and_unverified_targets(snapshot):
    index, _ = snapshot
    if "condition_sources" not in index.diagnostics:
        pytest.skip("旧包尚未存储场景组和回调证明")
    proofs = path_proofs(index)
    editor = {k: v for k, v in proofs.items() if v[0]["kind"] == "editor_suite"}
    assert len(editor) == 18 and sum(map(len, editor.values())) == 22
    assert all(p["marked"] for paths in editor.values() for p in paths)
    assert editor["234080103"][0]["member"] == 302
    assert editor["234080103"][0]["calls"] == ["perform:234083003"]
    assert {p["event"] for paths in editor.values() for p in paths} == {
        "InteractStart", "Event.CommonEvent.EnterQuestShowArea",
    }
    assert proofs["127200016"][0]["ports"][-3:] == ["FlowOut", "ConditionReached", "Out"]
    callbacks = {int(k) for k, v in proofs.items() if v[0]["kind"] == "parallel_callback"}
    assert callbacks == {600111704, 600111705, 600111706, 600111707, 600111712, 600111708, 600111709}
    assert proofs["600111704"][0]["trigger"] == "121600002_Trigger_600111704"
    assert proofs["600111704"][0]["calls"] == ["ongoing:610011070", "ongoing:610011111", "ongoing:610011101"]
    assert len({line for f in index.flows.values() if "parallel" in f for n in f["nodes"]
                for token in n.get("calls", ()) for line in index.media[token]["lines"]}) == 51
    missing = {
        key: condition_gap_reason(index, t, step=step)
        for key, step in index.steps.items() for t in step["completion"]["terms"] if t.get("incoming") == []
    }
    assert missing == {
        4080301: "no_matching_variable_write", 4132106: "empty_group_script",
        4211210: "isolated_step_without_entry", 4250904: "isolated_step_without_entry",
        9000503: "floor_mismatch", 231010301: "unbound_group_script", 231012303: "detached_switch",
        231012703: "isolated_step_without_entry", 234061402: "different_state_key",
        234067901: "group_asset_missing", 234068001: "group_asset_missing",
    }


@pytest.mark.parametrize(("side", "first", "member", "second"), [("F", "哲", 302, "080"), ("M", "铃", 301, "090")])
def test_snapshot_protagonist_and_timeline(snapshot, side, first, member, second):
    index, routes = snapshot
    rows = routes[side]
    assert 1010004 in tape_groups(index)[1]
    prologue = reading(index.media["perform:1000002"], rows, side)
    assert len(prologue) == 45 and prologue[0]["speaker"] == first
    assert [r["_depth"] for r in prologue[5:12]] == [0, 1, 1, 0, 1, 1, 0]
    assert len(reading(index.media["perform:124000028"], rows, side)) == 32
    movie = [row["source_key"] for row in reading(index.media["perform:50800002"], rows, side)]
    assert movie.index("CS_21_03_100") < movie.index("CS_21_03_" + second)
    paths = [p.first for p in passages(index, 4250903, False, side) if "perform:125000029" in p.first.calls]
    assert {e.entry["inputs"].get("ConfigIDIn") for e in paths} == {member, None}


@pytest.mark.parametrize("side", ["F", "M"])
def test_snapshot_choose_then_confirm_for_both_initial_chat_and_retry(snapshot, side):
    index, routes = snapshot
    conditions = []
    for passage in passages(index, 4240102, False, side):
        if passage.first.role == "completion":
            assert passage.first.calls[-1] == "ongoing:112401001"
            conditions.extend(continuation_notes(passage, index.media, routes[side], side).values())
    assert conditions == ["选「嗯，我们走吧」 → 确认"] * 2
    view = View(index, {4240102: {"target": "步骤"}}, side, False, False, routes[side])
    body = "\n".join(view.step(4240102, ""))
    assert body.count("以上 2 条路径在此汇合") == body.count("我来背着她走好了") == 1
    assert body.rindex("**继续条件**") < body.index("以上 2 条路径在此汇合") < body.index("我来背着她走好了")


@pytest.fixture(scope="module")
def legacy_snapshot(snapshot):
    index, _ = snapshot
    if not index.legacy:
        pytest.skip("旧包没有委托战斗索引")
    return index


def test_partner_invitation_two_entrances_and_one_memory(legacy_snapshot):
    i = legacy_snapshot
    assert i.diagnostics["partner_visits"] == {"pairs": 2}
    for start, meet in ((4025206, 4025207), (225070102, 225070103)):
        offer = i.steps[start]["partner_invite"]
        assert (offer["group"], offer["contact"], offer["terminal"], offer["meeting"]) == (
            200014,
            10001,
            20001414,
            meet,
        )
        visit = i.steps[meet]["partner_visit"]
        assert visit["invitation"] == start and visit["name"] == "安比"
        assert visit["partner"] == 101011 and visit["npc"] == 100172041
        assert visit["objects"] == [900118, 900153, 900124]
        assert visit["steps"] == [10050014, 10050063, 10050020]
        assert visit["parent"] == 10050062 and visit["memory"]["media"] == "perform:10040001"
        assert visit["memory"]["condition"] == dict(id=1090140003, step=10050020, kind=3014, state=3)
        assert visit_alternatives(i, visit) == [
            {
                "step": 225080101,
                "any": [
                    dict(meeting=225070103, step=225070103, state=3, condition=1040141010),
                    dict(meeting=4025207, step=4025209, state=1, condition=1090140096),
                ],
            }
        ]
    assert related_visit(i, 10050062, False) == related_visit(i, 10050020, True)
    assert related_visit(i, 4025208, True) is None
    assert "partner_invite" not in i.steps[4025212]
    assert all(not i.steps[k]["city_events"] for k in (4025206, 4025207, 225070102, 225070103))


def test_legacy_opening_and_rabbit_commission(legacy_snapshot):
    i = legacy_snapshot
    assert opening_episodes(i.legacy, i.episodes) == [1010001, 1010002, 1010003]
    assert [len(i.media[f"perform:{k}"]["lines"]) for k in (5000008, 5000009)] == [19, 1]
    (link,) = i.steps[10020002]["legacy"]
    assert link["mission"] == 10010001
    (item,) = linked_battles(i, link)
    assert item.level == 5040111
    assert [pt["value"] for pt in item.trace(i.legacy)["routes"][0]] == [1, 2, 5, 3, 4]
    assert item.before == ("perform:5000014",) and item.after == ("perform:1000004",)
    assert item.during[-3:] == ("perform:5000015", "perform:1000003", "perform:5000002")
    assert "perform:61000001" not in item.during
    p = chapter_plan(i, "Chapter00")
    hits = archive_matches(i, p.episodes, p.keys(i))
    assert [hits[1010004, pos][0].when for pos in range(2, 7)] == ["before", "during", "during", "during", "after"]
    between = between_entries(i, p.episodes, hits)
    assert [c["tokens"] for b in between if b["episode"] == 1010004 for c in b["calls"]] == [
        ["perform:30180031"],
        ["perform:30180032"],
    ]
    assert all(r["status"] == "agrees" for r in compare_pairs(i, p.episodes, hits))


def test_legacy_split_mission_recording_and_parallel_commissions(legacy_snapshot):
    i = legacy_snapshot
    assert [i.steps[k]["legacy"][0]["matched_episode"] for k in (10020010, 10020012)] == [1010005, 1010007]
    assert [
        b.event for k in (10020010, 10020011, 10020012) for b in linked_battles(i, i.steps[k]["legacy"][0])
    ] == [10101029, 19900017, 5040103]
    step = i.steps[10020205]
    assert step["completion"]["logic"] == "all"
    assert {link["mission"] for link in step["legacy"]} == {10010202, 10010203}
    first = chapter_plan(i, "Chapter01")
    hits = archive_matches(i, first.episodes, first.keys(i))
    for pos in (0, 1):
        assert any(
            a.when == "after" and a.task == 10020108 and a.battle.event == 10202102 for a in hits[1011005, pos]
        )


def test_rescue_missions_do_not_inherit_completion_from_another_route(legacy_snapshot):
    i = legacy_snapshot
    checks = [
        (k, link)
        for k, step in i.steps.items()
        for link in step.get("legacy", ())
        if link.get("condition_kind") == 3010
    ]
    assert len(checks) == 60 and len({k for k, _ in checks}) == 46
    for main, side, mission in [(10020261, 1203670110, 10019810), (10020264, 1203670115, 10019811)]:
        (link,) = i.steps[main]["legacy"]
        assert link["mission"] == mission and link["condition_kind"] == 3010 and link["state"] == 3
        assert i.steps[side]["legacy"] == [dict(mission=mission, listed=True, completed_by=[])]
    student = i.media["perform:3019010"]
    assert student["assets"]["F"] == student["assets"]["M"]
    actor = student["dialogue"][student["assets"]["M"]]["rescue_actor"]
    assert (actor["actor"], actor["slot"], actor["name"]) == (2176, 2, "胆小的女高中生")


def test_city_objectives_keep_the_three_music_conversations_unordered(snapshot):
    index, routes = snapshot
    if index.diagnostics.get("legacy", {}).get("locations", {}).get("cast_version") != 2:
        assert "city_clues" not in index.steps[4170214]
        return
    step = index.steps[4170214]
    assert not step["city_events"] and len(step["city_clues"]) == 3
    for key in (4090102, 4131101, 4160101, 4161103, 4183204, 4183207):
        assert "city_clues" not in index.steps[key]
    for side, lines in routes.items():
        view = View(index, {4170214: {"target": "听听大家对新歌的想法"}}, side, False, True, lines)
        text = "\n".join(city_chats(view, [4170214]))
        assert "交谈顺序未确定" in text and "计数一致" in text
        assert all(text.count(f"**{name}先开口**") == 1 for name in ("千夏", "南宫羽", "爱芮"))
        assert "601702" not in text


def test_old_city_meeting_uses_new_tags_for_the_same_pair(legacy_snapshot):
    i = legacy_snapshot
    meta = i.diagnostics["legacy"]["locations"]
    if "travel" not in meta:
        assert meta["npc_profiles"] == 14
        assert "city_departure" not in i.steps[4070118]
        return
    assert meta["npc_profiles"] == (25 if "gal_guests" in meta else 19)
    if "gal_guests" in meta:
        assert [guest["name"] for guest in meta["gal_guests"]] == ["急躁的市民", "悠闲的市民"]
        assert [v["media"] for v in i.steps[4070302]["city_clues"]] == ["perform:10700400"]
        assert [v["media"] for v in i.steps[4070303]["city_clues"]] == ["perform:10700410", "perform:807033003"]
        assert "city_clues" not in i.steps[4070306]
    assert [v["id"] for v in meta["travel"]["labels"]] == [8070108, 8070112]
    assert all(not v["enabled"] and f"transition:{v['id']}" not in i.legacy for v in meta["travel"]["labels"])
    assert [v["tag"] for v in meta["travel"]["visible"]] == [600701051, 600701052]
    assert {k for k, item in i.steps.items() if "city_departure" in item} == {4070111, 4070118}
    for k in (4070111, 4070118):
        step = i.steps[k]
        match = step["city_departure"]
        assert match["choice"]["transition"] == match["transition"]["id"]
        assert match["opening"]["M"]["name"] == "铃" and match["opening"]["F"]["name"] == "哲"
        assert match["following"] == step["city_path"]["next"][0]
        assert match["media"] not in {e["media"] for e in step.get("city_clues", ())}
        assert i.media[match["media"]]["registry_only"]
        assert i.media[match["encounter"]]["registry_only"]


def test_legacy_mission_specific_branch_and_missing_text(legacy_snapshot):
    i = legacy_snapshot
    main, alt = (battle(i.legacy, k) for k in (5040408, 11010404))
    assert main.level == alt.level and main.mission != alt.mission
    assert main.during[0] == "perform:10400250" and "perform:10400250" not in alt.during
    assert main.during.index("perform:10400250") < main.during.index("perform:10400252")
    for key in (1000004, 10090011, 1010028, 1010039, 1010050, 10600020):
        assert "dialogue" in i.media[f"perform:{key}"]
    assert i.media["perform:1010050"]["lines"] == ["EX_GalGame_2010007_BlackScene"]
    (card,) = occurrences(i, {"perform:1010050"})
    assert (card.episode, card.battle) == (1011014, 5040102)
    assert (card.previous, card.following) == ("perform:2010007", "perform:5010001")


def test_legacy_ongoing_group_callback_and_multiple_entry_ambiguity(legacy_snapshot):
    i = legacy_snapshot
    expanded = "interactions" in next(
        s for s in battle(i.legacy, 5040601).trace(i.legacy)["stages"] if s["area"] == 504060101
    )
    link = prerequisite(i, "ongoing:110651005")
    assert (link.step, link.mission, link.battle, link.previous) == (
        4065112,
        10010601,
        5040601,
        "perform:806513131" if expanded else "perform:806513130",
    )
    if expanded:
        assert prerequisite(i, "perform:806513131").previous == "perform:806513130"
        assert prerequisite(i, "perform:32500004").previous == "perform:32500017"
    assert prerequisite(i, "ongoing:110701507").previous == "ongoing:110701511"
    if "city_targets" in i.steps[4070105]:
        assert city_prerequisite(i, "ongoing:110651065").previous == "ongoing:110651064"
        assert city_prerequisite(i, "ongoing:110701045").previous == "ongoing:110701014"
        assert not city_prerequisite(i, "ongoing:110701018")  # two different task entrances
        paths = city_predecessors(i, "ongoing:110701018")
        assert {(p.step, p.graph, p.node, p.previous) for p in paths} == {
            (4070205, 407022, 73, "ongoing:110701047"),
            (4070206, 407024, 18, "ongoing:110701044"),
        }
        assert all(p.routes == ("F", "M") for p in paths)
        assert not city_prerequisite(i, "perform:10700420")  # another sequence output
        assert not city_prerequisite(i, "perform:10700070")  # optional opening
    assert not prerequisite(i, "ongoing:110651056")
    assert not prerequisite(i, "perform:806513130")
    b = battle(i.legacy, 5040601)
    assert "ongoing:110651005" in b.context and "ongoing:110651005" not in b.tokens


def test_legacy_journey_and_branches(legacy_snapshot):
    i = legacy_snapshot
    assert sum(k.startswith("mapping:") for k in i.legacy) == 18
    assert i.legacy["mapping:12010001"]["mission"] == 10010001
    prologue = chapter_plan(i, "Chapter00")
    assert [m["step"] for m in prologue.milestones] == [10020002, 10020007, 10020012]
    assert [len(t) for t in prologue.tracks] == [12, 13, 9]
    intro, alternate = (battle(i.legacy, k).trace(i.legacy) for k in (5040402, 5040404))
    assert [[p["value"] for p in path] for path in alternate["routes"]] == [
        [1, 2, 3, 4, 5],
        [1, 2, 6, 3, 4, 5],
    ]
    flags = []
    for trace, shared in ((intro, 10400120), (alternate, 10400150)):
        (flag,) = [s["switch"] for s in trace["stages"] if s.get("switch")]
        assert flag["prefix"] == [50400003] and flag["alternate"]["ids"] == [shared]
        assert (flag["when"], flag["then"]) == (0, 1)
        flags.append(flag["variable"])
    assert flags[0] == flags[1]


@pytest.mark.parametrize("fault", ["position", "order", "owner", "side", "avatar", "narration", "script"])
def test_quest_staging_requires_both_route_occurrences_and_an_unambiguous_position(snapshot, fault, monkeypatch):
    index, routes = snapshot
    if "season_staging" not in index.diagnostics:
        pytest.skip("快照没有带任务编号的切场站位")
    facts = check_staging(index, routes=routes)
    assert {(entry["step"], entry["media"]) for entry in facts} == {
        (10021203, "perform:801013001"), (225030101, "perform:30100306"),
        (225040101, "perform:30100307"), (225040101, "perform:30100308"),
    }
    assert all(r["context_only"] and not r["trigger_verified"] for r in facts)
    actors = index.diagnostics["city_objectives"]["staging"]["actors"]
    if fault == "position":
        who = next(a for a in actors if a["tag"] == 600101001)
        monkeypatch.setitem(who, "position", "Zero_NPCPos_Main_100212030_1")
    elif fault == "order":
        monkeypatch.setitem(index.steps[10021204]["city_path"], "previous", [10021202])
    elif fault == "owner":
        monkeypatch.setitem(index.legacy["object:201113"], "owners", [225040101, 225030101])
    elif fault == "side":
        monkeypatch.setitem(routes["F"]["CH01_Chat_801013001_0009"], "speaker", "考官")
    elif fault == "avatar":
        who = next(a for a in actors if a["tag"] == 201114)
        monkeypatch.setitem(who, "avatar", 2011)
    elif fault == "narration":
        occ, = routes["M"]["CH01_Chat_801013001_0008"]["perform"]["occurrences"]
        monkeypatch.setitem(occ, "node_type", "MainCityChatPlayStoryNode")
    else:
        script, = index.media["perform:801013001"]["dialogue"].values()
        monkeypatch.setitem(script, "city_marks", list(reversed(script["city_marks"])))
    with pytest.raises(ValueError, match="切场"):
        check_staging(index, routes=routes)


@pytest.fixture(scope="module")
def epilogue_data(snapshot):
    index, routes = snapshot
    if "epilogue_sequence" not in index.diagnostics:
        pytest.skip("该包没有尾音整章顺读")
    assert index.diagnostics["epilogue_sequence"].get("windows")
    return index, {**routes["M"], **routes["F"]}


def test_epilogue_runtime_and_public_reading_have_different_scopes(epilogue_data):
    index, corpus = epilogue_data
    check_objectives(index)
    verify_epilogue(index, corpus)
    facts = verify_sequence(index, corpus)
    route = index.diagnostics["epilogue_route"]
    assert len(route["graphs"]) == 10
    assert len(route["order"]) == 44
    assert len(route["steps"]) == 12
    assert all(not index.steps[k]["city_events"] for k in route["steps"])
    assert set(route["separate"]) == {4070206, 4070305}
    assert route["order"][route["order"].index(4070116) + 1:][:11] == route["window"]["segment"]
    assert route["window"]["resume"] == 4070117
    assert route["steps"][-1] == 4070307
    assert route["checkpoints"]["steps"][4:7] == [4070113, 4070201, 4070209]
    assert facts["perform:807013004"]["review"]["step"] == 4070103
    assert facts["perform:807013014"]["review"]["step"] == 4070113
    assert facts["perform:807023010"]["review"]["role"] == "reported"
    assert facts["perform:10700245"]["same_text"] == "perform:807023004"
    assert not facts["perform:10700420"].get("city_after")
    assert facts["perform:10700420"]["city_call"]["step"] == 4070306
    assert facts["perform:10700070"]["interaction"] == dict(npc=600701013, interact=600701007, call=82)
    route = index.steps[4070210]["city_reading"]
    assert route["scenes"][-1]["placement"]["comparisons"] == [
        dict(tag=600702012, distance=1.035), dict(tag=600702010, distance=7.023)
    ]
    assert route["commission"]["activation"]["quest"] == 4070209
    assert route["commission"]["completion"]["quest"] == 10010704
    assert "city_reading" not in index.steps[4070206]
    assert "city_reading" not in index.steps[4070305]


def test_resolution_is_context_only_even_for_the_same_words_in_two_scripts(epilogue_data):
    index, _ = epilogue_data
    assert sequence_location(index, "perform:10700235")["steps"] == [4070203, 4070204]
    assert sequence_location(index, "perform:807023004")["same_text"] == "perform:10700245"
    assert sequence_location(index, "perform:807023006")["steps"] == [4070209]
    assert sequence_location(index, "ongoing:110701018")["also"] == 4070206
    assert sequence_location(index, "ongoing:110701044")["kind"] == "separate"
    assert sequence_location(index, "perform:807013024")["conditional"]
    assert sequence_location(index, "perform:807013017") is None


def test_epilogue_uses_independent_conditions_and_the_correct_triggering_arm(epilogue_data):
    index, _ = epilogue_data
    support = index.diagnostics["epilogue_sequence"].get("support")
    if not support:
        pytest.skip("旧包没有第二组独立对照")
    assert [c["activation"]["quest"] for c in support["commissions"]] == [
        4070104, 4070108, 4070208, 4070209, 4070118
    ]
    assert [c["mission"] for c in support["commissions"]] == [10010701,10010702,10010703,10010704,10010705]
    assert support["pendant"]["earlier"]["condition"] == 1040140651
    assert support["pendant"]["later"]["quest"] == 4070116
    assert support["pendant"]["later"]["scene"]["media"] == "perform:10700320"
    assert support["pendant"]["requires"]["quest"] == 40702
    assert support["home"]["transition"] == 8070122
    assert support["home"]["comparisons"]["F"][0] == dict(step=4070118, tag=600701046, distance=0.951)
    assert support["home"]["comparisons"]["M"][0]["tag"] == 600701047
    assert support["rest"]["positions"]["F"].endswith("BedFemale")
    assert support["rest"]["positions"]["M"].endswith("BedMale")
    assert [v["tag"] for v in support["port_actors"]] == [600702010,600702012]
    assert [v["parameter"] for v in support["port_actors"]] == ["0","2"]
    small, penguin = support["photo_feedback"]
    assert len(small["visible"]) == 4 and len(penguin["visible"]) == 6
    assert set(small["hidden"]) == {600701024,*penguin["visible"]}
    assert set(penguin["hidden"]) == {600701024,*small["visible"]}
    first, second = support["search"]["stops"]
    assert first["parallel"]["speech"] == 35 and first["parallel"]["move"] == 30
    assert second["tag"] == 600702005
    other = support["search"]["separate"]
    assert other["parallel"]["point"] == second["parallel"]["point"]
    assert other["camera"]["actor"] == 600702015
    assert other["camera"]["target"] == second["tag"] and other["exit"] == 22


@pytest.mark.parametrize("fault", ["journey","bed","clue","disabled","birds","fork","camera","actor"])
def test_epilogue_rejects_mismatched_interaction_and_unlock_state(epilogue_data, fault, monkeypatch):
    index, corpus = epilogue_data
    if not index.diagnostics["epilogue_sequence"].get("support"):
        pytest.skip("旧包没有第二组独立对照")
    source=index.diagnostics["city_objectives"]
    if fault == "journey":
        monkeypatch.setitem(index.journey[1070202], "next", [1070204])
    elif fault == "bed":
        bed=index.steps[4070121]["city_objective"]["objects"][0]
        monkeypatch.setitem(bed["alternate"],"position",bed["position"])
    elif fault == "clue":
        clue=next(v for v in source["clues"] if v["id"]==1032)
        monkeypatch.setitem(clue,"quest",4070110)
    elif fault=="disabled":
        monkeypatch.delitem(index.legacy,"transition:8070122")
    elif fault=="birds":
        item=index.media["perform:807013025"]
        script=item["dialogue"][item["assets"]["M"]]
        monkeypatch.setitem(script, "city_marks",[v for v in script["city_marks"] if v[3]!=600701068])
    elif fault=="actor":
        target=index.steps[4070210]["city_objective"]["objects"][0]
        monkeypatch.setitem(target,"pose",index.steps[4070209]["city_objective"]["objects"][0]["pose"])
    else:
        flow=index.flows[index.steps[4070206]["city_events"][0]["flow"]]
        program=flow["city_navigation"]["program"]
        replacement=[]
        for n, kind, inputs, outputs in program["nodes"]:
            if fault=="camera" and n==44:
                inputs=[[*pin[:3],15.0] if pin[1]=="CheckCameraAngle" else pin for pin in inputs]
            if fault=="fork" and n==11:
                outputs=[pin for pin in outputs if pin[1]!="Then_1"]
            replacement.append([n,kind,inputs,outputs])
        monkeypatch.setitem(program,"nodes",replacement)
    with pytest.raises(ValueError,match="尾音|整章"):
        verify_sequence(index,corpus)


@pytest.mark.parametrize("fault", ["parent", "checkpoint", "condition", "graph", "visibility", "target",
                                   "position", "text", "case", "level", "order", "alias", "independent"])
def test_epilogue_rechecks_both_scripts_and_routed_words(epilogue_data, fault, monkeypatch):
    index, corpus = epilogue_data
    steps = index.steps
    seq = index.diagnostics["epilogue_sequence"]
    data = index.diagnostics["city_objectives"]
    verify = verify_epilogue
    if fault == "parent":
        monkeypatch.setitem(steps[4070118], "parent", 40702)
    elif fault == "checkpoint":
        check = next(c for c in data["checkpoints"] if c["id"] == 1011)
        monkeypatch.setitem(check, "steps", list(reversed(check["steps"])))
    elif fault == "condition":
        monkeypatch.setitem(steps[4070116]["completion"]["terms"][0], "state", 1)
    elif fault == "graph":
        graph = next(g for g in data["graphs"] if g["task"] == 4070107)
        monkeypatch.setitem(graph, "task", 4070108)
    elif fault == "visibility":
        item = index.media["perform:807013024"]
        script = item["dialogue"][item["assets"]["F"]]
        marks = [m for m in script["city_marks"] if not (m[2] == "hide" and m[3] == 600701063)]
        monkeypatch.setitem(script, "city_marks", marks)
    elif fault == "target":
        target = steps[4070125]["city_objective"]["objects"][0]
        monkeypatch.setitem(target, "interactions", [])
    elif fault == "position":
        target = steps[4070210]["city_objective"]["objects"][0]
        other = steps[4070209]["city_objective"]["objects"][0]
        monkeypatch.setitem(target, "location", other["location"])
    elif fault == "text":
        interior = index.media["perform:807023010"]["lines"][9]
        monkeypatch.setitem(corpus[interior], "text", "无关对白")
    elif fault == "case":
        monkeypatch.setitem(steps[4070111]["city_reading"], "context_only", False)
    elif fault == "level":
        stage = index.legacy["level:10106003"]["trace"]["stages"][0]
        monkeypatch.setitem(next(c for c in stage["calls"] if c["node"] == 38), "before", [53])
    elif fault == "order":
        verify = verify_sequence
        monkeypatch.setitem(seq, "windows", list(reversed(seq["windows"])))
    elif fault == "alias":
        verify = verify_sequence
        first = index.media["perform:807023004"]["lines"][0]
        monkeypatch.setitem(corpus[first], "text", "另一次醒来")
    else:
        verify = verify_sequence
        monkeypatch.setitem(steps[4070305], "city_targets", [])
    with pytest.raises(ValueError, match="尾音|整章"):
        verify(index, corpus)
