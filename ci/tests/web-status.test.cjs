const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync("catalog/local-checks.js", "utf8");
const workflow = fs.readFileSync(".github/workflows/neuro-program-tests.yml", "utf8");
const caller = workflow.match(/uses: (Lubnysash1980\/cybra-node\/\.github\/workflows\/independent-verification\.yml)@([0-9a-f]{40})/);
assert.ok(caller);
const names = ["L1 Source and queue", "L2 Executor", "L3 Worker", "L4 Core", "L5 Web menu", "L6 Termux and Task Bar", "L7 Verification verdict"];

async function runMenu(change = () => {}) {
  const sha = "a".repeat(40);
  const branch = "feature/neuro-program-creation-20261201";
  const run = {id: 123, head_sha: sha, head_branch: branch, path: ".github/workflows/neuro-program-tests.yml",
    event: "push", run_attempt: 2, status: "completed", conclusion: "success",
    referenced_workflows: [{sha: caller[2], path: caller[1] + "@" + caller[2]}]};
  const jobs = names.map(name => ({run_id: run.id, head_sha: sha, name: "independent / " + name,
    status: "completed", conclusion: "success"}));
  change(run, jobs);
  const nodes = new Map();
  class Element {
    constructor() { this.textContent = ""; this.events = {}; this.children = []; }
    replaceChildren(...items) { this.children = items; this.textContent = items.map(x => x.textContent ?? x).join(""); }
    append(item) { this.children.push(item); }
    addEventListener(event, handler) { this.events[event] = handler; }
  }
  const document = {addEventListener() {}, createElement: () => new Element(), getElementById(id) {
    if (!nodes.has(id)) nodes.set(id, new Element());
    return nodes.get(id);
  }};
  const fetch = async url => {
    const path = new URL(url).pathname;
    let body;
    if (path.includes("/commits/")) body = {sha};
    else if (path.includes("/workflows/")) body = {workflow_runs: [{id: 123, head_sha: sha, head_branch: branch}]};
    else if (path.endsWith("/actions/runs/123")) body = run;
    else if (path.endsWith("/actions/runs/123/attempts/2/jobs")) body = {jobs};
    else throw new Error("Unexpected GitHub route");
    return {ok: true, json: async () => body};
  };
  vm.runInNewContext(source, {document, window: {addEventListener() {}}, fetch, AbortSignal});
  await nodes.get("refreshCi").events.click();
  return nodes.get("ciResult").textContent;
}

test("only the canonical seven jobs in the pinned workflow establish success", async () => {
  assert.match(await runMenu(), /7\/7 · success/);
});
test("a missing, duplicate, failed or stale job cannot complete verification", async () => {
  for (const change of [
    (_, jobs) => jobs.pop(),
    (_, jobs) => jobs.push(jobs[0]),
    (_, jobs) => { jobs[0].head_sha = "b".repeat(40); },
    (_, jobs) => { jobs[2].conclusion = "failure"; },
    (run) => { run.conclusion = "failure"; }
  ]) assert.doesNotMatch(await runMenu(change), /7\/7 · success/);
});
test("an untrusted verifier or changed revision yields no displayed success", async () => {
  for (const change of [
    run => { run.referenced_workflows = []; },
    run => { run.referenced_workflows[0].sha = "c".repeat(40); },
    run => { run.head_sha = "b".repeat(40); }
  ]) assert.match(await runMenu(change), /Версію незалежної перевірки не підтверджено/);
});

test("catalog work is user-initiated, single-shot, and stops when the tab is hidden or closed", () => {
  const elements = new Map();
  const documentEvents = {};
  const windowEvents = {};
  const workers = [];
  const document = {
    hidden: false,
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, {addEventListener(event, cb) {this[event] = cb;}});
      return elements.get(id);
    },
    addEventListener(event, cb) {documentEvents[event] = cb;}
  };
  class Worker {
    constructor() {workers.push(this);}
    postMessage(value) {assert.equal(value, "verify");}
    terminate() {this.stopped = true;}
  }
  vm.runInNewContext(source, {document, Worker, window: {addEventListener(event, cb) {windowEvents[event] = cb;}}});
  const start = elements.get("verifyStart").click;
  assert.equal(workers.length, 0);
  start();
  start();
  assert.equal(workers.length, 1);
  document.hidden = true;
  documentEvents.visibilitychange();
  start();
  assert.equal(workers.length, 1);
  assert.equal(workers[0].stopped, true);
  document.hidden = false;
  documentEvents.visibilitychange();
  assert.equal(workers.length, 1);
  start();
  workers[0].onmessage({data: {ok: true, count: 123}});
  workers[0].onerror();
  assert.equal(workers[1].stopped, undefined);
  windowEvents.pagehide();
  assert.equal(workers[1].stopped, true);
});
