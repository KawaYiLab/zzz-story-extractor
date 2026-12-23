"""Read the section-local control instructions of GalGame and city dialogue assets."""

from __future__ import annotations

import hashlib
import struct
from collections import Counter

from ..odin import Node, OdinError
from ..perform_graph import (
    _text_fields,
    asset_hash,
    graph_from_raw,
    has_story_sections,
    perform_objects,
    sequence,
    story_sections,
)
from .chat_timelines import timeline_call
from .city_positions import city_marks, opening_actor
from .city_ui import ui_actions
from .gal_staging import entrances
from .playback_resources import Resources
from .rescue_chat import rescue_actor, rescue_cast
from .transition_text import requests

_JUMP = {"GalJumpChapterNode", "MainCityChatJumpChapterNode"}
_CHOICE = {"GalTransitionNode", "MainCityChatTransitionNode"}
_CONDITION = {"GalConditionNode", "MainCityChatConditionNode"}
_POPUP = "MainCityChatShowConfirmPopupNode"
_INTERFACE = "MainCityChatShowUINode"
_TRACK = "MainCityChatQuestTrackNode"
_EXIT = "MainCityChatSetExitChatTransitionNode"
_SYNC = "MainCityChatSyncServerDataNode"
_TERMINAL = {_EXIT, "MainCityChatQuestRecommendNode"}
_LINEAR = {
    "GalActionPlayNode",
    "GalPlayStoryNode",
    "GalPlayPictureStoryNode",
    "GalPlaySubStoryNode",
    "GalSubNarratorNode",
    "GalSwitchSceneNode",
    "GalSwitchSceneGroupNode",
    "GalWhiteSwitchSceneNode",
    "GalPlayNoAvatarStoryNode",
    "GalSoundActionNode",
    "GalPlayBGMNode",
    "GalPlayStoryMultiSpeakerNode",
    "GalShow3DModelNode",
    "GalSetSpecialsNode",
    "MainCityChatPlayStoryNode",
    "MainCityChatActionPlayNode",
    "MainCityChatLookIKNode",
    "MainCityChatTransitionWithActionsNode",
    "MainCityChatBlackScreenNode",
    "MainCityChatSetSpecialsNode",
    "MainCityChatChangeActorsNode",
    "MainCityChatCallCameraEffectNode",
    "MainCityChatPlayTimelineNode",
    "MainCityChatShow3DModelNode",
    "MainCityChatDelayNode",
}


def _target(branch: Node) -> list[int]:
    return [branch.get("bindSectionIndex"), branch.get("bindSubSectionIndex")]


def _name(node: Node) -> str:
    return (node.type_name or "").split(",")[0].rsplit(".", 1)[-1] if isinstance(node, Node) else ""


def _message_id(node: Node, expected: str) -> int | None:
    config = node.get("Config")
    if _name(config) != expected:
        return None
    key = config.get("MessageGroupId")
    if type(key) is not int or key <= 0:
        raise OdinError("invalid_message_group")
    return key


def _instruction(node: Node, address: tuple[int, int], final: bool, *, text=None, menus=False) -> dict:
    kind = _name(node)
    declared = (node.get("sectionIdx"), node.get("subSectionIdx"))
    if declared not in ((None, None), address):
        raise OdinError("address_mismatch")
    if menus and kind in {"MainCityChatRandomNextNode", "MainCityChatRandomChoiceNode"}:
        if not final:
            raise OdinError("instruction_after_random")
        if kind == "MainCityChatRandomNextNode":
            branches = sequence(node.get("nextList"))
            if not branches or any(_name(b) != "MainCityChatBranchItem" for b in branches):
                raise OdinError("invalid_random_branch")
            return {"random": [_target(b) for b in branches]}
        options = sequence(node.get("transitionList"))
        if not options or any(_name(b) != "MainCityChatRandomChoiceDisplayItem" for b in options):
            raise OdinError("invalid_random_choice")
        return {"shuffle": [[b.get("textKey"), _target(b), b.get("groupId")] for b in options]}
    if not final and kind in _JUMP | _CHOICE | _CONDITION | _TERMINAL | {_POPUP, _INTERFACE, _TRACK, _SYNC}:
        raise OdinError("instruction_after_branch")
    if kind in _TERMINAL:
        # No in-dialogue successor. This does not establish what happens
        # after the chat closes (for instance, a configured transition).
        if any(_text_fields(node)):
            raise OdinError("unexpected_terminal_text")
        return {"say": []}
    if kind == _POPUP:
        return {"confirm": [_target(node.get(key)) for key in ("OnConfirmNext", "OnCancelNext")]}
    if kind == _INTERFACE:
        destinations = [_target(branch) for branch in sequence(node.get("transitionList"))]
        if key := _message_id(node, "MainCityChatShowMessageConfig"):
            return {"message": [key, destinations]}
        return {"ui": destinations}
    if kind == _SYNC:
        if not (key := _message_id(node, "MainCityChatSyncMessageConfig")) or any(_text_fields(node)):
            raise OdinError("unsupported_sync")
        return {"sync": key}
    if kind == _TRACK:
        options = sequence(node.get("questList"))
        if not options or any(_name(b) != "MainCityChatQuestTrackItem" for b in options):
            raise OdinError("unsupported_quest_track")
        return {"track": [[b.get("questId"), _target(b)] for b in options]}
    if kind in {"MainCityChatSetSpecialsNode", "GalSetSpecialsNode"}:
        values = {}
        for entry in sequence(node.get("Specials")):
            key, value = entry.get("Name"), entry.get("Value")
            if not isinstance(key, str) or type(value) is not int or key in values:
                raise OdinError("invalid_result_value")
            if key:
                values[key] = value
        return {"set": values} if values else {"say": []}
    if kind in _JUMP:
        return {"jump": [node.get("chapterIndex"), node.get("subIndex")]}
    if kind in _CONDITION:
        options = sequence(node.get("conditionList"))
        if (
            node.get("conditionKey") != "Gender"
            or len(options) != 2
            or {b.get("value") for b in options} != {1, 2}
        ):
            raise OdinError("unsupported_condition")
        return {"gender": {"M" if b.get("value") == 1 else "F": _target(b) for b in options}}
    if kind in _CHOICE:
        conditional = node.get("conditionTransitionList")
        if conditional is not None and sequence(conditional):
            raise OdinError("conditional_options")
        options = sequence(node.get("transitionList"))
        if not options or any(not b.get("textKey") or b.get("itemType", 0) != 0 for b in options):
            raise OdinError("unsupported_options")
        return {"options": [[b.get("textKey"), _target(b)] for b in options]}
    if menus and kind == "MainCityChatModifyCameraNode" and final:
        # ChapterTGS ends on a zero-duration camera handoff. Only this
        # terminal form is known to contain neither speech nor a jump.
        camera, blend = node.get("CameraParam"), node.get("BlendParam")
        if (
            node.get("nodeType") == 41 and _name(camera) == "MainCityChatCameraParamPassThrough"
            and type(camera.get("Target")) is int
            and [(e.name, e.value) for e in camera.entries] == [("Target", 1)]
            and _name(blend) == "CameraTrackBlending"
            and [(e.name, e.value) for e in blend.entries] == [("duration", 0.0), ("curve", "")]
            and all(e.name in {"nodeMark", "editorStackId", "editorStackType", "allowSkip", "nodeType",
                               "CameraParam", "BlendParam"} for e in node.entries)
        ):
            return {"say": []}
    if kind not in _LINEAR:
        raise OdinError("unsupported_" + kind)
    keys = [key for _, _, key in _text_fields(node)]
    if kind == "MainCityChatTransitionWithActionsNode" and keys == ["0"] and text is not None:
        cfg = node.get("Cfg")
        if (
            _name(cfg) == "TransitionWithActionsCfg"
            and cfg.get("IsTransition") is False
            and cfg.get("DialogueKey") == "0"
            and "0" not in text
        ):
            return {"say": []}
    return {"say": keys}


def dialogue_nodes(
    raw: bytes,
    *,
    marks: list | None = None,
    transitions: list | None = None,
    interfaces: list | None = None,
    timeline_calls: list | None = None,
    staging: list | None = None,
    actor: dict | None = None,
    rescue: dict | None = None,
    cast: list | None = None,
    text=None,
    menus: bool = False,
) -> list[list[dict]]:
    _, parts = story_sections(raw)
    if not parts or not parts[0]:
        raise OdinError("no_entry")
    result = []
    for section, group in enumerate(parts):
        if any(not isinstance(node, Node) for node in group):
            raise OdinError("null_node")
        # A few older city assets keep jump instructions after the terminal
        # choice. Preserve their addresses for control_graph to check that
        # neither protagonist can actually enter that suffix.
        tail = len(group)
        while tail and _name(group[tail - 1]) == "MainCityChatJumpChapterNode":
            tail -= 1
        after_options = tail > 0 and _name(group[tail - 1]) == "MainCityChatTransitionNode"
        result.append(
            [
                _instruction(
                    node,
                    (section, position),
                    position + 1 == len(group)
                    or (after_options and position >= tail - 1)
                    or (
                        _name(node) == _EXIT
                        and position + 2 == len(group)
                        and _name(group[-1]) in {"MainCityChatSetSpecialsNode", _SYNC}
                    ),
                    text=text,
                    menus=menus,
                )
                for position, node in enumerate(group)
            ]
        )
    if staging is not None:
        staging.extend(entrances(parts))
    if marks is not None:
        marks.extend(city_marks(parts))
    if transitions is not None:
        transitions.extend(requests(parts))
    if interfaces is not None:
        interfaces.extend(ui_actions(parts))
    if timeline_calls is not None:
        for section, group in enumerate(parts):
            for pos, node in enumerate(group):
                if _name(node) == "MainCityChatPlayTimelineNode" and (call := timeline_call(node, section, pos)):
                    timeline_calls.append(call)
    if actor is not None and (info := opening_actor(parts[0], text)):
        actor.update(info)
    if rescue is not None and (binding := rescue_actor(parts, text)):
        rescue.update(binding)
    if cast is not None:
        cast.extend(rescue_cast(parts, text))
    return result


def bubble_nodes(raw: bytes, *, allow_overlap=False) -> list[list]:
    """Overlaps require a separate check of the active speakers in the reading layer."""
    _, parts = story_sections(raw)
    if not parts or len(parts) != 1 or len(parts[0]) < 2:
        raise OdinError("unsupported_bubble_sections")
    opener, *nodes = parts[0]
    if _name(opener) != "GalActionPlayNode" or (opener.get("sectionIdx"), opener.get("subSectionIdx")) != (0, 0):
        raise OdinError("unsupported_bubble_entry")
    actions = sequence(opener.get("actionList"))
    if len(actions) != 1 or _name(actions[0]) != "GalBubbleAction":
        raise OdinError("unsupported_bubble_action")
    cues = []
    for n, node in enumerate(nodes, 1):
        if _name(node) != "GalBubbleStoryNode" or (node.get("sectionIdx"), node.get("subSectionIdx")) != (0, n):
            raise OdinError("unsupported_bubble_node")
        key, start, stop = node.get("Text"), node.get("StartTime"), node.get("EndTime")
        if (
            not isinstance(key, str)
            or not key
            or type(start) is not int
            or type(stop) is not int
            or not 0 <= start < stop
        ):
            raise OdinError("invalid_bubble_sequence")
        cues.append([key, start, stop])
    # Keep the original node positions for verification. Some scripts
    # store the second timed cue before the first one in their array.
    timed = sorted(cues, key=lambda c: c[1])
    if not allow_overlap and any(a[2] > b[1] for a, b in zip(timed, timed[1:])):
        raise OdinError("overlapping_bubble_cues")
    return cues


def scan_dialogues(
    resources: Resources, wanted: set[str], bubbles=(), text=None, *, retain_occurrences=(), rescue_city=False
) -> tuple[dict, dict]:
    results = {}
    skipped = Counter()
    conflicts = set()
    seen = set()
    errors = {}
    for block, paths in sorted(resources.locate(wanted).items()):
        keys = {asset_hash(path): path for path in paths}
        if len(keys) != len(paths):
            skipped["hash_collision"] += len(paths)
            continue
        for cab, contents in resources.cabs(block):
            if not has_story_sections(contents):
                continue
            try:
                objects = list(perform_objects(contents, keys, errors=errors))
            except (ValueError, KeyError, EOFError, IndexError, struct.error):
                skipped["invalid_container"] += 1
                continue
            for asset, obj, raw in objects:
                if asset in seen:
                    conflicts.add(asset)
                    continue
                seen.add(asset)
                try:
                    marks = []
                    transitions = []
                    interfaces = []
                    timeline_calls = []
                    staging = []
                    actor = {}
                    rescue = {}
                    cast = []
                    if asset in bubbles:
                        script = {"cues": bubble_nodes(raw, allow_overlap=asset in retain_occurrences)}
                    else:
                        script = {
                            "sections": dialogue_nodes(
                                raw,
                                marks=marks,
                                transitions=transitions,
                                interfaces=interfaces,
                                timeline_calls=timeline_calls,
                                staging=staging if "/GalGame/Chapter" in asset else None,
                                actor=actor,
                                rescue=rescue if "/Chat/ChapterTGS/" in asset else None,
                                cast=cast if rescue_city and "/Chat/ChapterTGS/" in asset else None,
                                text=text,
                                menus=asset in retain_occurrences,
                            )
                        }
                    if asset in retain_occurrences:
                        script["occurrences"] = graph_from_raw(raw).occurrences
                except (ValueError, AttributeError, KeyError, TypeError, IndexError, struct.error) as exc:
                    skipped[str(exc) if isinstance(exc, OdinError) else "invalid_schema"] += 1
                    continue
                results[asset] = {
                    "block": block,
                    "cab": cab,
                    "object": obj,
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    **script,
                }
                if marks:
                    results[asset]["city_marks"] = marks
                if interfaces:
                    results[asset]["city_ui"] = interfaces
                if timeline_calls:
                    results[asset]["timeline_calls"] = timeline_calls
                if staging:
                    results[asset]["gal_staging"] = staging
                if actor:
                    results[asset]["city_actor"] = actor
                if rescue:
                    results[asset]["rescue_actor"] = rescue
                if cast:
                    results[asset]["rescue_cast"] = cast
                if transitions:
                    results[asset]["transition_requests"] = transitions
    if conflicts:
        skipped["duplicate_container_entry"] = len(conflicts)
    if errors:
        skipped["invalid_reference"] = len(errors)
    for key in conflicts | errors.keys():
        results.pop(key, None)
    return results, {
        "requested": len(wanted),
        "resolved": len(results),
        "skipped": dict(skipped),
        "missing_or_invalid": sorted(wanted - results.keys()),
    }
