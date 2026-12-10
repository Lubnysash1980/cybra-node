"""Offline unified CYBRA Hub evidence page; no network or publishing."""
import html
from site_builder.control_panel import render
from site_builder.actions_adapter import from_actions
from site_builder.golden_rehearsal import render_hub_evidence
from site_builder.release_status import VALID

def unified_page(manifest, runs, sha, *, sync="unavailable",
                 integrity="unavailable", rehearsal="unavailable",
                 publish="unavailable"):
    if not isinstance(manifest, dict) or manifest.get("revision") != sha:
        raise ValueError("manifest revision does not match requested commit")
    if any(value not in VALID for value in (sync, integrity, rehearsal, publish)):
        raise ValueError("invalid evidence status")
    status = from_actions(runs, sha, sync=sync, integrity=integrity, publish=publish)
    fragment = render_hub_evidence(
        build=status["checks"]["build"], sync=sync, integrity=integrity,
        rehearsal=rehearsal, publish=publish)
    base = render(manifest)
    if not base.endswith("</html>"):
        raise ValueError("unexpected control panel template")
    return base[:-7] + fragment + "</html>"
