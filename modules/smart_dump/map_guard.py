"""Pure planning guard for trusted CYBRA component, task and permission maps.
Does not dispatch tasks, grant permissions, or execute patches.
"""
from dataclasses import dataclass

@dataclass(frozen=True)
class Component:
    priority: int
    actions: frozenset
    parent: str = ""

@dataclass(frozen=True)
class Task:
    component: str
    action: str
    executor: str
    dependencies: tuple = ()
    resources: tuple = ()

def plan(components, tasks, grants, completed=(), occupied=()):
    """Return eligible tasks in priority order and reasons for blocked tasks.

    Maps and completion evidence must be supplied by the trusted scheduler,
    not by a task submitter. Executor grants contain (component, action) pairs.
    """
    done, busy = set(completed), set(occupied)
    blocked, priorities = {}, {}
    for key, task in tasks.items():
        comp = components.get(task.component)
        if comp is None:
            blocked[key] = "unknown_component"
            continue
        seen = set()
        node = task.component
        levels = []
        while node:
            if node in seen or node not in components:
                blocked[key] = "invalid_hierarchy"
                break
            seen.add(node)
            entry = components[node]
            if type(entry.priority) is not int or not 0 <= entry.priority <= 3:
                blocked[key] = "invalid_priority"
                break
            levels.append(entry.priority)
            node = entry.parent
        if key in blocked:
            continue
        # The hierarchy is explicit; child priorities cannot outrank their parent.
        if levels != sorted(levels, reverse=True):
            blocked[key] = "invalid_hierarchy_priority"
            continue
        if (task.action not in comp.actions or
                (task.component, task.action) not in grants.get(task.executor, ())):
            blocked[key] = "permission_denied"
            continue
        if any(dep not in tasks for dep in task.dependencies):
            blocked[key] = "unknown_dependency"
            continue
        priorities[key] = comp.priority

    # Detect cycles and propagate invalid dependencies without recursion.
    pending = set(priorities)
    ordered = set()
    while pending:
        invalid = {k for k in pending if any(d in blocked for d in tasks[k].dependencies)}
        for k in invalid:
            blocked[k] = "blocked_dependency"
        pending -= invalid
        ready = {k for k in pending if set(tasks[k].dependencies) <= ordered}
        if not ready:
            if invalid:
                continue
            for k in pending:
                blocked[k] = "cyclic_or_blocked_dependency"
            break
        ordered.update(ready)
        pending -= ready

    valid = set(priorities) - set(blocked)
    # Priority inheritance affects ordering only, never the grant map.
    for _ in range(len(valid)):
        changed = False
        for k in valid:
            for d in tasks[k].dependencies:
                if d in valid and priorities[d] > priorities[k]:
                    priorities[d] = priorities[k]
                    changed = True
        if not changed:
            break
    eligible = []
    selected = set(busy)
    executors = set()
    for k in sorted(valid - done, key=lambda k: (priorities[k], k)):
        t = tasks[k]
        if not set(t.dependencies) <= done:
            blocked[k] = "waiting_dependency"
        elif t.executor in executors or set(t.resources) & selected:
            blocked[k] = "resource_busy"
        else:
            eligible.append(k)
            selected.update(t.resources)
            executors.add(t.executor)
    return {"ready": eligible, "blocked": blocked,
            "priority": {k: priorities[k] for k in sorted(valid)}}
