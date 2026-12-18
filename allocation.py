"""Assign an ordered wave to authorized hosts and shared provider budgets."""
from collections import Counter, defaultdict, deque

_ANY = object()
_END = object()


def _matcher(candidates, free, budgets):
    """Return a one-task augmenting-path search on a fresh residual network."""
    graph = defaultdict(dict)

    def edge(a, b, capacity):
        graph[a][b] = capacity
        graph[b][a] = 0

    # A pin enters its provider directly. Only flexible tasks can be reassigned
    # through a reverse edge to _ANY. Both pass through the same quota edge.
    for agent, capacity in budgets.items():
        if capacity > 0:
            edge(_ANY, ("in", agent), capacity)
            edge(("in", agent), ("out", agent), capacity)
    for host, providers in candidates.items():
        capacity = free.get(host, 0)
        if capacity > 0:
            edge(("host", host), _END, capacity)
            for agent in providers:
                if budgets.get(agent, 0) > 0:
                    edge(("out", agent), ("host", host), capacity)

    def take(agent):
        start = _ANY if agent is _ANY else ("in", agent)
        queue = deque([start])
        parent = {start: None}
        while queue and _END not in parent:
            node = queue.popleft()
            for nxt, capacity in graph[node].items():
                if capacity and nxt not in parent:
                    parent[nxt] = node
                    queue.append(nxt)
        if _END not in parent:
            return False
        node = _END
        while node != start:
            prev = parent[node]
            graph[prev][node] -= 1
            graph[node][prev] += 1
            node = prev
        return True

    return take


def _coverage(tasks, pinned, candidates, free, budgets, used, diversify):
    """Best total provider coverage, or -1 if this suffix cannot be placed."""
    take = _matcher(candidates, free, budgets)
    covered = set(used)
    flexible = 0
    for task in tasks:
        if task not in pinned:
            flexible += 1
        elif not take(pinned[task]):
            return -1
        else:
            covered.add(pinned[task])

    # After the pins, try one slot per unseen provider before any repeats.
    # A feasible set of provider slots can always be extended to a maximum
    # matching, since every remaining task accepts any free slot.
    if diversify:
        for agent in budgets:
            if flexible and agent not in covered and take(agent):
                flexible -= 1
                covered.add(agent)
    if any(not take(_ANY) for _ in range(flexible)):
        return -1
    return len(covered) if diversify else 0


def allocate(tasks, pinned, candidates, free, budgets, rank, diversify, limit):
    """Return (task, agent, host) tuples, preserving task and host priority.

    Capacities already exclude outstanding work. rank(agent, slots_used) returns
    a higher-is-better key. No input is mutated.
    """
    # Augment in priority order, retaining every earlier admitted task but
    # allowing its placement to move. A failed pin need not block later tasks.
    take = _matcher(candidates, free, budgets)
    selected = []
    for task in tasks:
        if len(selected) >= limit:
            break
        if take(pinned.get(task, _ANY)):
            selected.append(task)

    free, budgets = dict(free), dict(budgets)
    used = Counter()
    result = []
    target = _coverage(selected, pinned, candidates, free, budgets, used, diversify)
    for i, task in enumerate(selected):
        options = []
        # Leave room for upcoming fixed providers in the first diverse slots.
        horizon = max(0, target - len(used))
        upcoming = {pinned[t] for t in selected[i + 1:i + horizon] if t in pinned}
        for pos, (host, providers) in enumerate(candidates.items()):
            if free.get(host, 0) <= 0:
                continue
            for agent in providers:
                if budgets.get(agent, 0) <= 0 or pinned.get(task, agent) != agent:
                    continue
                fresh = diversify and not used[agent]
                key = (fresh, fresh and agent not in upcoming, -pos, rank(agent, used[agent]))
                options.append((key, agent, host))

        # Fix the best choice that preserves both wave size and provider mix.
        for _, agent, host in sorted(options, key=lambda x: x[0], reverse=True):
            budgets[agent] -= 1
            free[host] -= 1
            coverage = _coverage(selected[i + 1:], pinned, candidates, free, budgets,
                                 set(used) | {agent}, diversify)
            if coverage == target:
                result.append((task, agent, host))
                used[agent] += 1
                break
            budgets[agent] += 1
            free[host] += 1
        else:
            raise RuntimeError("no assignment preserves the admitted wave")
    return result
