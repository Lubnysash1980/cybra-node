"""Audit supplied task histories; do not mutate or execute tasks."""
TRANSITIONS = {
    "pending_review":{"awaiting_requirements_review","cancelled"},
    "awaiting_requirements_review":{"ready_for_staging","cancelled"},
    "ready_for_staging":{"creation_review_only","cancelled"},
    "creation_review_only":{"reviewed","rejected"},
    "reviewed":set(), "rejected":set(), "cancelled":set(),
}
def audit(tasks):
    seen = set()
    issues = []
    for task in tasks:
        key = task.get("id")
        if not isinstance(key,str) or not key or key in seen:
            issues.append("missing or duplicate task ID")
        else:
            seen.add(key)
        history = task.get("history")
        if not isinstance(history,list) or not history or history[0] != "pending_review" or any(s not in TRANSITIONS for s in history):
            issues.append("invalid history")
            continue
        if any(b not in TRANSITIONS[a] for a,b in zip(history,history[1:])) or task.get("status") != history[-1]:
            issues.append("invalid transition or current status")
    return {"ok":not issues,"issues":issues,"mutated":False}
