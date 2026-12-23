"""Check the independent rescue path, its detached message and the two 'Family' conditions."""

from __future__ import annotations

from scripts.branch_history import BASELINE, digest
from scripts.branch_rescue_history import DETACHED, OLD, PARENT, ROUTE, TWINS, UNLINKED
from scripts.branch_rescue_messages import attach_letters
from scripts.branch_state_checks import _versions
from zzz_story.playback.city_route import require, track


def _coverage(source, client):
    samples = source["state_checks"]["rescue_history"]
    texts = source["state_checks"]["rescue_text"]
    versions, full = list(source["snapshots"]), list(source["counts"])
    baseline = _versions(samples, "搜救配置", versions)
    latest = _versions(texts, "搜救原文", full)
    require(latest == dict(**client["text"], messages=client["letters"]["words"])
            and len(texts) == 2 and texts[1]["versions"] == [BASELINE]
            and texts[0]["data"]["description"] != latest["description"]
            and texts[0]["data"]["messages"] == latest["messages"]
            and texts[0]["data"]["targets"] == latest["targets"], "搜救私信、目标或交谈说明的版本不符")
    coverage = {field: [v for g in samples if g["data"][field] for v in g["versions"]]
                for field in ("original", "alternate", "graph_checked", "defaults_checked", "letter_gates_checked")}
    old, new = source["rescue_route"]["replays"]
    require(coverage["original"] == versions == old["versions"] + new["versions"]
            and coverage["alternate"] == new["versions"]
            and coverage["graph_checked"] == [v for v, ref in source["snapshots"].items()
                                              if "MainCityGraphConfig" in ref["sha256"]]
            and coverage["defaults_checked"] == coverage["letter_gates_checked"] == old["versions"] + [BASELINE],
            "搜救历史配置的覆盖版本不符")
    for group in samples:
        rec = group["data"]
        menu = rec["menu"]
        require(bool(menu) == rec["alternate"], "秘闻入口和任务版本不符")
        if menu:
            require(menu["parent"] == PARENT and menu["episode"] == new["episode"] and menu["tape"] == new["tape"]
                    and menu["contacts"] == [10157, 10158], "秘闻录像入口或联系人不符")
            if BASELINE in group["versions"]:
                require(group["versions"] == [BASELINE] and menu["start"] == client["start"]
                        and menu["gate"]["expression"] == "1040140931&1040140060"
                        and menu["gate"]["checks"] == [[1040140931, 10021185, 3], [1040140060, 10020223, 3]]
                        and menu["separate_check"] == dict(expression="1140140039", checks=[[1140140039, 10020266, 3]])
                        and menu["tape_resources"] == [10107], "秘闻入口检查或单独的旧工地条件不符")
            else:
                require(menu["gate"] is None and menu["separate_check"] is None and "start" not in menu
                        and menu["tape_resources"] == client["tape_resources"]
                        and menu["task_resources"] in (None, client["task_resources"]), "秘闻入口沿用了缺失的条件或资源")
    coverage.update(text=full, old_description=texts[0]["versions"], menu=baseline["menu"], menu_version=BASELINE)
    return coverage


def _family(index, source):
    old, new = source["rescue_route"]["replays"]
    checks = [dict(id=1005003, expression="1200140067", logic="single", checks=[[1200140067, 10020280, 3]]),
              dict(id=1005003, expression="1140140039|1640006702", logic="any",
                   checks=[[1140140039, 10020266, 3], [1640006702, 1203670116, 3]])]
    for fact, gate in zip(checks, (old, new), strict=True):
        require([v for g in source["state_checks"]["rescue_history"] if g["data"]["achievement"] == fact
                 for v in g["versions"]] == gate["versions"], "家人成就与回放的版本或检查目标不符")
    access = index.diagnostics.get("season_access", {})
    verified = access.get("status") == "checked"
    if verified:
        awards = [g for g in access["gates"] if g["source"] == "Achievement" and g["reader"] == 1005003]
        expected = [dict(id=k, kind=3014, arguments=f"ID:{step}|State:{state}", quest=step, state=state)
                    for k, step, state in checks[1]["checks"]]
        require(len(awards) == 1 and awards[0]["title"] == dict(source_key="AchievementName_1005003", text="家人")
                and awards[0]["rule"] == dict(expression=checks[1]["expression"], logic="any", terms=expected),
                "当前家人成就的任选条件与历史不符")
    return dict(current_checked=verified, variants=[dict(**c, versions=g["versions"])
                                                  for c, g in zip(checks, (old, new), strict=True)])


def _check_tasks(index, quests, client):
    city = client["city"]
    for name, keys, owner in (("original", OLD, 10030250), ("alternate", TWINS, PARENT)):
        fields = ("name_key", "kind", "description_key", "target_key")
        ids = [[k, *[quests[k][f] for f in fields]] for k in (*keys, owner)]
        require(digest(ids) == city[name]["keys"] and not quests[owner]["previous"] and not quests[owner]["next"],
                "搜救任务或父项关联变化")
        for k in keys:
            q, row = quests[k], city[name]["tasks"][str(k)]
            if k in (*DETACHED, UNLINKED):
                require(q["previous"] == q["next"] == [], "独立任务已接入搜救路线")
            if k == 10020267 and k not in index.steps:
                continue
            step = index.steps[k]
            path = step["city_path"]
            require((step["parent"] or 0) == row["parent"] and path["label_key"] == row["label"]
                    and step.get("city_targets", []) == row["targets"]
                    and all(q[f] == path[f] for f in ("previous", "next"))
                    and all(step[f]["expression"] == row[f] for f in ("activation", "completion")),
                    f"搜救任务的前后关系、目标或条件与客户端不符 {k}")
            if k in TWINS:
                require(step["resource_groups"] == client["task_resources"]
                        and not any(step.get(f) for f in ("city_letters", "city_events", "phase_events")),
                        "秘闻任务出现私信、脚本或资源组变化")
    require(client["text"] == dict(targets=digest([quests[k]["target"] for k in OLD]),
                                   description=digest(" ".join(quests[10020280]["description"].split())),
                                   twins=digest([[quests[k]["target"], quests[k]["description"]] for k in TWINS])),
            "搜救目标或秘闻原文变化")
    require(index.steps[10020268]["completion"] == dict(expression="1040890013", logic="single",
                                                        terms=[dict(id=1040890013, kind=3089, arguments="")]),
            "报平安私信读取的独立步骤变化")
    path = track(index, ROUTE[0], ROUTE[-1])
    require(path == list(ROUTE) and {k for k, r in index.steps.items() if r["parent"] == PARENT} == set(TWINS),
            "秘闻双向路线或所属任务变化")
    return path


def attach_comparison(index, quests, source, proof, messages):
    if not proof:
        return
    route, client = source["rescue_route"], proof["client"]
    coverage = _coverage(source, client)
    path = _check_tasks(index, quests, client)
    other = route["independent_path"]
    require(other["steps"] == path[6:-1] and other["detached"] == UNLINKED
            and index.episodes[12222201]["tape"]["resource_groups"] == client["tape_resources"]
            and index.episodes[12222201]["tape"]["name"] == "只是录像店平凡的一天"
            and index.episodes[12222201]["name"] == quests[PARENT]["name"], "秘闻与独立搜救路线不一致")
    targets = client["city"]["alternate"]["tasks"]
    other.update(steps=path, targets=[dict(step=k, target=quests[k]["target"], **targets[str(k)]) for k in path],
                 isolated=dict(step=UNLINKED, target=quests[UNLINKED]["target"], **targets[str(UNLINKED)]),
                 tape=10018, episode=12222201, static_order_verified=True, runtime_order_verified=False,
                 trigger_verified=False)
    route.update(samples=coverage, family=_family(index, source), isolated_steps=list(DETACHED),
                 registrations=client["registrations"], actor_locations=client["positions"],
                 original=client["city"]["original"], alternate=client["city"]["alternate"])
    attach_letters(route, client["letters"], messages, coverage["text"])
