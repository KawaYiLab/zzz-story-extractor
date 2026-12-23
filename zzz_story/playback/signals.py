"""A Timeline callback can be ordered only when the sending marker is documented."""

from __future__ import annotations

import struct
from collections import defaultdict

from ..sources.playback_resources import Resources
from ..sources.timeline_events import scan_tracks
from .evidence import Evidence


def resources(item: dict) -> set[str]:
    if item["kind"] != "Timeline":
        return set()
    return {v for v in (item.get("assets") or {"resource": item.get("resource")}).values() if v}


def _receivers(flow: dict) -> dict[str, list[int]]:
    result = defaultdict(list)
    for node in flow["nodes"]:
        if node["kind"] == "OnTimeline_Event":
            event = node["inputs"].get("ListenEvent")
            if isinstance(event, str) and event:
                result[event].append(node["id"])
    return result


def signal_links(flow: dict, media: dict[str, dict]) -> list[dict]:
    targets = _receivers(flow)
    if not targets:
        return []
    links = []
    for node in flow["nodes"]:
        for pos, token in enumerate(node.get("calls", ())):
            item = media[token]
            for signal in item.get("signals", ()):
                if signal["resource"] not in resources(item):
                    raise ValueError(f"时间轴与演出资源不符 {token}")
                for target in targets.get(signal["event"], ()):
                    links.append(
                        {
                            "node": node["id"],
                            "position": pos,
                            "media": token,
                            "receiver": target,
                            **signal,
                        }
                    )
    return links


def connect_signals(index: Evidence, assets: Resources) -> None:
    requested = {
        t
        for f in index.flows.values()
        if _receivers(f)
        for n in f["nodes"]
        for t in n.get("calls", ())
        if resources(index.media[t])
    }
    requested.update(t for t, m in index.media.items() if m["lines"] and resources(m))
    names = {name for t in requested for name in resources(index.media[t])}
    try:
        markers, voices, report = scan_tracks(assets, names)
    except (OSError, ValueError, KeyError, struct.error) as exc:
        # The optional Unity marker track can be absent even when the
        # gameplay Data archive and story voice cache are available.
        index.diagnostics["timeline"] = {"status": "unavailable", "reason": type(exc).__name__}
        return
    for token in sorted(requested):
        item = index.media[token]
        found = [signal for name in sorted(resources(item)) for signal in markers.get(name, ())]
        if found:
            item["signals"] = found
        clips = [clip for name in sorted(resources(item)) for clip in voices.get(name, ())]
        if clips:
            item["voice_clips"] = clips
    total = 0
    for flow in index.flows.values():
        if links := signal_links(flow, index.media):
            flow["signal_links"] = links
            total += len(links)
    index.diagnostics["timeline"] = {**report, "links": total, "voice_clips": sum(map(len, voices.values()))}


def precedes(flow: dict, first: int, offset: int, second: int, media: dict[str, dict]) -> bool:
    """The left call must occur before the sender. The right path starts at its listener."""
    a, b = flow["paths"][first], flow["paths"][second]
    if a.get("route") and b.get("route") and a["route"] != b["route"]:
        return False
    nodes = {n["id"]: n for n in flow["nodes"]}
    calls = [(key, i) for key in a["nodes"] for i, _ in enumerate(nodes[key].get("calls", ()))]
    for link in flow.get("signal_links", ()):
        if link["receiver"] != b["nodes"][0] or (link["node"], link["position"]) not in calls[offset:]:
            continue
        item = media[link["media"]]
        paths = item.get("assets")
        if paths and (route := a.get("route") or b.get("route")) and paths.get(route) != link["resource"]:
            continue
        return True
    return False
