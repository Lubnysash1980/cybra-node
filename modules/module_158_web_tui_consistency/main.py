"""Compare structured catalog capabilities with supplied TUI/web view models."""
def audit(capabilities, tui_options, web_ids):
    issues = []
    ids = [x["id"] for x in capabilities]
    options = [x["menuOption"] for x in capabilities]
    if len(set(ids)) != len(ids) or len(set(options)) != len(options):
        issues.append("duplicate capability")
    if len(set(web_ids)) != len(web_ids) or set(web_ids) != set(ids):
        issues.append("web capability mismatch")
    if not set(options).issubset(set(tui_options)):
        issues.append("missing TUI option")
    return {"ok":not issues,"issues":issues,"browser_tested":False}
