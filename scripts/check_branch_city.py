"""Reproduce the client-side comparison for all 167 steps, including those without a target actor."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.branch_assets import reviewed  # noqa: E402
from scripts.branch_city_tables import (  # noqa: E402
    PROJECTION,
    SEARCH,
    TIPS,
    CityTables,
    check_search,
    registration_changes,
    tip_text,
)
from scripts.branch_history import CURRENT  # noqa: E402
from scripts.checked_inputs import checked_inputs, reviewed_projection  # noqa: E402
from zzz_story.playback.city_route import require  # noqa: E402
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.sources.legacy_tables import _table  # noqa: E402
from zzz_story.sources.playback_tables import rows  # noqa: E402

TABLES = ("QuestConfig", "ConditionConfig", "MainCityQuest", "MainCityObject", "MainCityObjectState",
          "InteractData", "MainCityGraphConfig", "MainCityGameplayMode", "OngoingTipsConfig", "Perform")


def client_city(data):
    city = _table(data, "MainCityQuest")
    tips = {}
    for r in rows(data.tables["OngoingTipsConfig"].data):
        if r.number(0) in TIPS:
            pair = r.number(0), r.number(4)
            require(pair not in tips, "客户端寻找塞蕾娜的沿途对白位置重复")
            tips[pair] = [r.text(i) for i in (5, 6, 7)]
    return CityTables(
        tasks={k: [r.number(2), r.text(6), r.number(10), r.number(11), list(r.numbers(37)), list(r.numbers(38))]
               for k, r in city.items()},
        objects={k: [r.number(1), r.text(2), r.number(24), list(r.numbers(41))]
                 for k, r in _table(data, "MainCityObject").items()},
        poses={k: [r.text(i) for i in range(3, 12)] for k, r in _table(data, "MainCityObjectState").items()},
        actions={k: [r.text(2)] for k, r in _table(data, "InteractData").items()},
        sections={k: [list(r.numbers(36)), list(r.numbers(39)), r.text(19)] for k, r in city.items()},
        graphs={k: [r.text(1), r.text(2), list(r.numbers(3)), list(r.numbers(4)), r.text(6)]
                for k, r in _table(data, "MainCityGraphConfig").items()},
        modes={k: [r.number(1), list(r.numbers(9)), list(r.numbers(7))]
               for k, r in _table(data, "MainCityGameplayMode").items()},
        tips=tips,
        perform={k: [r.number(1), r.text(2), r.text(3)] for k, r in _table(data, "Perform").items()},
    )


def inventory(source, tables, cache, outside):
    manifest = CorpusReader(source).manifest
    require(manifest["source_version"] == CURRENT, "主城客户端版本不符")
    bindings, data, text, _ = checked_inputs(manifest, tables, cache, TABLES)
    city = client_city(data)
    quests = {
        k: [r.text(1), r.number(2), r.text(3), r.text(4), sorted(r.numbers(23)), sorted(r.numbers(30)),
            r.text(11), r.text(12)]
        for k, r in _table(data, "QuestConfig").items() if k in SEARCH
    }
    rules = {k: [r.number(4), r.text(1), r.number(5), r.number(6)] for k, r in _table(data, "ConditionConfig").items()}
    tips = check_search(city, quests, rules, outside)
    scripts = reviewed()
    require(registration_changes(scripts, city.perform, tips)["same"] == len(scripts), "客户端演出登记不符")
    tags = {tag for k in outside for tag in city.tasks[k][-1]}
    poses = {city.objects[tag][2] for tag in tags if city.objects[tag][2]}
    actions = {a for tag in tags for a in city.objects[tag][3]}

    def select(group, keys):
        return {str(k): group[k] for k in sorted(keys)}

    return dict(sources=bindings, tasks=select(city.tasks, outside), sections=select(city.sections, outside),
                objects=select(city.objects, tags), poses=select(city.poses, poses), actions=select(city.actions, actions),
                tips=select(tips, TIPS), tip_text=tip_text(tips, text))


def main():
    from scripts.build_branch_history import outside_steps, render

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--tables", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=Path("data/cache/3.4.0"))
    parser.add_argument("--reading", type=Path, default=Path("build/season1-city"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    snapshot = inventory(args.source, args.tables, args.cache, outside_steps(args.reading))
    output = render(snapshot)
    if args.output:
        args.output.write_text(output, encoding="utf-8", newline="\n")
    else:
        require(render(reviewed_projection(PROJECTION, snapshot)) == output, "路线外主城目标或演出登记需要复核")
    print(f"已核对 {len(snapshot['tasks'])} 个主城任务、{len(snapshot['objects'])} 个目标对象及两条寻找路线")


if __name__ == "__main__":
    main()
