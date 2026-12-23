"""Render one pass through a question menu without ever executing game scripts."""

from __future__ import annotations

from collections import defaultdict

Address = tuple[int, int]


def _back_edges(edges: dict) -> list[tuple[Address, int, Address]]:
    first = (0, 0)
    pending = [(first, enumerate(edges[first]))]
    seen = {first}
    active = {first}
    returns = []
    while pending:
        node, children = pending[-1]
        for pos, child in children:
            if child in active:
                returns.append((node, pos, child))
            elif child not in seen:
                pending.append((child, enumerate(edges[child])))
                seen.add(child)
                active.add(child)
                break
        else:
            pending.pop()
            active.remove(node)
    return returns


def mark_returns(nodes: dict, edges: dict) -> None:
    """Replace only natural menu returns in the temporary projection.

    Every path to the jump must have passed through the menu. One-way
    infinite loops, loops into linear speech, and cycles with multiple
    entries do not establish a question a player can return to.
    """
    backs = _back_edges(edges)
    if not backs:
        return
    menus = defaultdict(set)
    labels = {}
    for source, _, target in backs:
        # A few menus repeat the introductory question as well. Require
        # a single straight line of speech before the next decision.
        menu = target
        label = target
        chain = set()
        while "say" in nodes[menu] and len(edges[menu]) == 1 and menu not in chain:
            if not nodes[menu]["say"] and label == menu:
                label = edges[menu][0]
            chain.add(menu)
            menu = edges[menu][0]
        if "options" not in nodes[menu] or len(set(edges[menu])) < 2 or source == target:
            raise ValueError("loop")
        labels[target] = label
        menus[target].add(source)

    # A path reaching the tail while avoiding the header would introduce
    # an unsupported entry into the middle of a question.
    for menu, sources in menus.items():
        seen = {menu}
        pending = [(0, 0)]
        while pending:
            node = pending.pop()
            if node in seen:
                continue
            if node in sources:
                raise ValueError("loop")
            seen.add(node)
            pending.extend(edges[node])

    predecessors = defaultdict(set)
    for source, children in edges.items():
        for child in children:
            predecessors[child].add(source)
    # An explicitly unbound option is an opaque boundary, never a
    # successful exit. It can still stop the single-pass reading.
    stops = [n for n in predecessors if not edges[n]]
    bounded = set(stops)
    while stops:
        for parent in predecessors[stops.pop()]:
            if parent not in bounded:
                bounded.add(parent)
                stops.append(parent)
    if not menus.keys() <= bounded:
        raise ValueError("loop")

    for n, (source, pos, menu) in enumerate(backs):
        leaf = (-2, n)
        nodes[leaf] = {"return": labels[menu]}
        edges[leaf] = []
        edges[source][pos] = leaf


def menu_exits(nodes: dict, edges: dict, order: list[Address]) -> dict[Address, Address]:
    """For an enclosing choice, leave a repeatable menu via its sole exit.

    Keep the exit branch inside the menu in the reading. Only a later
    common suffix may be shared with a branch that bypasses the menu.
    """
    targets = {n["return"] for n in nodes.values() if "return" in n}
    if not targets:
        return {}
    leaves = {}
    result = {}
    for addr in order:
        children = edges[addr]
        leaves[addr] = set().union(*(leaves[c] for c in children)) if children else {nodes[addr].get("return")}
        if addr not in targets or "options" not in nodes[addr]:
            continue
        exits = [c for c in children if leaves[c] != {addr}]
        if len(exits) == 1 and addr not in leaves[exits[0]]:
            result[addr] = exits[0]
            leaves[addr] = leaves[exits[0]]
    return result
