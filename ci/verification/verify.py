"""Trusted runner. Only read Git blobs on the host. Run candidate Python and Bash in disposable containers."""
import hashlib
import json
import os
from pathlib import Path
import resource
import secrets
import subprocess
import sys
import tempfile

IMAGE = "python@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
ROOT = Path("candidate").resolve()


def blob(path):
    return subprocess.check_output(["git", "-C", str(ROOT), "show", "HEAD:" + path])


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def trial(argv, stdin=""):
    name = "cybra-test-" + secrets.token_hex(6)
    command = ["docker", "run", "--rm", "-i", "--name", name, "--network=none",
               "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
               "--user=65534:65534", "--pids-limit=40", "--cpus=1", "--memory=256m",
               "--log-driver=none", "--tmpfs", "/tmp:rw,nosuid,nodev,size=24m,mode=1777",
               "--mount", f"type=bind,source={ROOT},target=/src,readonly",
               "--tmpfs", "/src/.git:ro,size=1m",
               "--workdir=/src", "--env=HOME=/tmp", "--env=PYTHONDONTWRITEBYTECODE=1", IMAGE, *argv]
    with tempfile.TemporaryFile() as output:
        try:
            rc = subprocess.run(command, input=stdin.encode(), stdout=output, stderr=subprocess.DEVNULL,
                                timeout=30, preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (131072, 131072))).returncode
        finally:
            subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        require(rc == 0, f"Sandbox command {argv[0]} failed ({rc})")
        output.seek(0)
        return output.read(131072).decode()


def source():
    catalog = json.loads(blob("catalog/contracts.json"))
    queue = json.loads(blob("catalog/neuro_creation_queue.json"))
    entries = {row["id"]: row for row in catalog["items"]}
    tasks = queue["tasks"]
    require(len(entries) == len(catalog["items"]) > 0, "Empty or duplicate catalog")
    require(len(tasks) == len(entries) and {r["catalogId"] for r in tasks} == set(entries), "Queue coverage mismatch")
    for task in tasks:
        require(task["autoApply"] is False and task["name"] == entries[task["catalogId"]]["name"], "Incorrect queue task")
    sources = [item["source"] for item in entries.values() if item["type"] == "solidity-source"]
    require(sources, "Solidity inventory is empty")
    for record in sources:
        body = blob(record["path"])
        digest = hashlib.sha1(b"blob " + str(len(body)).encode() + b"\0" + body).hexdigest()
        require(digest == record["blobSha"], "Stale Solidity blob: " + record["path"])


def executor():
    marker = secrets.token_hex(7)
    code = """import sys, json
sys.path.insert(0, '/src/modules/module_121_parlament')
import executor
item = {'level':'auto', 'target':sys.argv[1], 'action':'chmod_exec', 'action_name':'test'}
calls = []
executor.actions.execute = lambda *args, **kwargs: (calls.append(args) or (True, 'ok'))
done, held = executor.auto_execute([item], verbose=False)
print(json.dumps([done, [i['target'] for i in held], calls]))
"""
    result = json.loads(trial(["python", "-I", "-B", "-c", code, marker]))
    require(result == [[], [marker], []], "Executor did not keep the action pending")


def worker():
    marker = secrets.token_hex(7)
    code = """import sys, json
sys.path.insert(0, '/src/modules/module_350_controller_worker')
import worker
bad, _ = worker._run("echo unsafe")
good, text = worker._run(["/bin/echo", sys.argv[1]])
print(json.dumps([worker._worker_actions_allowed(), bad != 0, good, text]))
"""
    require(json.loads(trial(["python", "-I", "-B", "-c", code, marker])) == [False, True, 0, marker],
            "Worker permission or argv behavior changed")


def core():
    code = """import sys, json
sys.path.insert(0, '/src/modules/module_500_neuro')
import readiness
data = json.load(sys.stdin)
print(json.dumps(readiness.calculate(data)['true100']))
"""
    item = {"id": secrets.token_hex(5), "name": "probe", "priority": "P0", "acceptance": ["probe"],
            "required": True, "status": "verified", "evidence": ["fixture"]}
    for rows, expected in [([], False), ([item], True), ([dict(item, evidence=[])], False),
                           ([dict(item, status="partial")], False)]:
        payload = json.dumps({"workstreams": [{"items": rows}], "completion_rule": "all"})
        require(json.loads(trial(["python", "-I", "-B", "-c", code], payload)) is expected,
                "Core readiness accepted missing evidence or rejected a valid fixture")


def termux():
    output = trial(["bash", "termux/cybra-menu.sh"], "9\n\n0\n")
    require("Невідомий пункт" in output and "CYBRA CONTROL MENU" in output, "Termux menu navigation failed")
    bar = trial(["bash", "CYBRA_AI_TASK_BAR.sh"], "2\n0\n")
    require("AI Task Bar" in bar and '"review_only"' in bar, "Task Bar did not run the catalog scan")
    check = trial(["bash", "-c", """source <(sed -n '/^action_ai_taskbar() {/,/^}/p' modules/module_19_contract_tui_menu/bin/cybra_menu.sh)
export CYBRA_ROOT=/src
action_ai_taskbar"""], "2\n0\n")
    require('"review_only"' in check, "Menu 045 did not reach the real Task Bar")


if __name__ == "__main__":
    tests = {"source": source, "executor": executor, "worker": worker, "core": core, "termux": termux}
    layer = sys.argv[1]
    if layer != "source":
        subprocess.run(["docker", "pull", IMAGE], check=True, stdout=subprocess.DEVNULL)
    tests[layer]()
    print(f"Verified {layer}")
