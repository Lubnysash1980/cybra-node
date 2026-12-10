"""Isolated Golden Smart Dump recovery rehearsal, never a live restore."""
import json
import shutil
import tempfile
from pathlib import Path, PurePosixPath
from site_builder.golden_integrity import verify
from site_builder.release_status import summarize, render_status

def rehearse(source, manifest):
    source = Path(source)
    manifest = Path(manifest)
    before = verify(source, manifest)
    if before["status"] != "passed":
        return {"status": "failed", "reason": "source integrity failed"}
    entries = json.loads(manifest.read_text(encoding="utf-8"))["files"]
    with tempfile.TemporaryDirectory(prefix="cybra-rehearsal-") as temp:
        root = Path(temp)
        for name in entries:
            relative = PurePosixPath(name)
            origin = source.joinpath(*relative.parts)
            destination = root.joinpath(*relative.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(origin, destination)
        after = verify(root, manifest)
    return {"status": after["status"], "files": after["files"], "mode": "isolated-rehearsal"}

def render_hub_evidence(build="unavailable", sync="unavailable",
                        integrity="unavailable", publish="unavailable",
                        rehearsal="unavailable"):
    if rehearsal not in ("passed", "failed", "pending", "unavailable"):
        raise ValueError("invalid rehearsal status")
    # Rehearsal is independent of integrity and never authorizes publication.
    return render_status(summarize(build, sync, integrity, publish)).replace(
        "</section>", "<p>Golden Smart Dump rehearsal: " + rehearsal + "</p></section>")
