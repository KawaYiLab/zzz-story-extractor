"""Follow explicit game result writes, independent of the order of the UI outputs."""

from __future__ import annotations

import re

from ..sources.city_ui import ui_positions

_PATH = re.compile(r"Data/ScriptConfig/Perform/Data/Chat/PasserBy/(PasserBy_Chat_Chapter[0-9]+_([0-9]+))\.asset")


def result_writes(proof, action):
    """Only two disjoint, terminal straight-line branches that write opposite values."""
    if not action or action["kind"] != "game":
        return ()
    parts = proof["sections"]
    i, j = action["at"]
    branches = parts[i][j].get("ui", ())
    if len(branches) != 2 or len({s for s, _ in branches}) != 2:
        return ()
    values = []
    for s, n in branches:
        if n != 0 or s == i or not 0 <= s < len(parts):
            return ()
        writes = []
        for pos, node in enumerate(parts[s]):
            if set(node) == {"say"}:
                continue
            if set(node) != {"set"} or set(node["set"]) != {"GameCompleted"}:
                return ()
            writes.append((s, pos, node["set"]["GameCompleted"]))
        if len(writes) != 1 or type(writes[0][-1]) is not int:
            return ()
        values.append(writes[0])
    return tuple(values) if {v for _, _, v in values} == {0, 1} else ()


def game_results(proof, action):
    return tuple(value for _, _, value in result_writes(proof, action))


def game_labels(proof, action):
    return tuple("小游戏完成" if v else "小游戏未完成" for v in game_results(proof, action))


def interaction_calls(index):
    """A view-object member must actually pass this Perform to StartChatNew."""
    return {
        ref["media"]
        for flow in index.flows.values()
        for ref in flow["member_bindings"]
        if ref["call"] == "StartChatNew"
        and ref["argument"] == "ChatId"
        and ref["variable"] == "ChatPerformID"
        and any(p["event"] == "Interact_OnInteracting" and p["nodes"][-1] == ref["node"] for p in ref["paths"])
    }


def game_path(item):
    assets = item.get("assets", {})
    if (
        item.get("kind") == "Chat"
        and item.get("binding") == "perform_asset"
        and not item.get("registry_only")
        and assets.keys() == {"M", "F"}
        and assets["M"] == assets["F"]
        and (match := _PATH.fullmatch(assets["M"] or ""))
        and item["id"] == "perform:" + match[2]
    ):
        return assets["M"]
    return None


def game_opening(item, scripts, key, link):
    """A player prompt immediately precedes the game. The success text can be shared."""
    path = game_path(item)
    if (
        not path
        or key != path.rsplit("/", 1)[1][:-6] + "_01"
        or scripts.keys() != {path}
        or link.get("assets") != [path]
        or link.get("sides") != ["F", "M"]
        or len(link.get("occurrences", ())) != 1
        or any(
            link.get(k)
            for k in (
                "copy_of",
                "voice_keys",
                "paired_keys",
                "paired_key",
                "explicit_gender",
                "is_option",
                "is_narration",
            )
        )
    ):
        return False
    hit = link["occurrences"][0]
    proof = scripts[path]
    n = hit.get("node")
    if (
        type(n) is not int
        or n < 0
        or hit.get("section") != 0
        or hit.get("asset") != path
        or hit.get("node_type") != "MainCityChatPlayStoryNode"
        or hit.get("parent_node_type") != "MainCityChatPlayStoryNode"
        or hit.get("text_field") != "dialogueKey"
        or hit.get("avatar") != "Common_MainCharacterName"
        or type(hit.get("actor_id")) is not int
        or hit["actor_id"] != 0
        or any(hit.get(k) is not False for k in ("hide_name", "is_option", "is_narration"))
    ):
        return False
    action = ui_positions(proof).get((0, n + 1))
    results = game_results(proof, action)
    parts = proof["sections"]
    if not results or len(parts) != 3 or parts[0][:-1] != [{"say": []}] * n + [{"say": [key]}]:
        return False
    targets = parts[0][-1]["ui"]
    done = targets[results.index(1)][0]
    other = targets[results.index(0)][0]
    # These are effects of the game, not evidence of a main-quest position.
    marks = proof.get("game_changes", proof.get("city_marks", ()))
    return (
        len([k for node in parts[done] for k in node.get("say", ())]) == 1
        and not any(node.get("say") for node in parts[other])
        and parts[done][0].get("say")
        and len(marks) == 2
        and marks[0] == [done, 0, "hide", action["npc"]]
        and marks[1][:3] == [done, 0, "show"]
        and len(marks[1]) == 4
        and type(marks[1][3]) is int
        and marks[1][3] > 0
        and marks[1][3] != action["npc"]
    )
