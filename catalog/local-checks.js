"use strict";

(() => {
  const get = id => document.getElementById(id);
  let worker = null;
  function finish(message) {
    if (worker) worker.terminate();
    worker = null;
    get("verifyStop").disabled = true;
    get("verifyStart").disabled = false;
    get("verifyResult").textContent = message;
  }
  get("verifyStart").addEventListener("click", () => {
    if (worker || document.hidden) return;
    try {
      const current = new Worker("./catalog-worker.js");
      worker = current;
      get("verifyStart").disabled = true;
      get("verifyStop").disabled = false;
      get("verifyResult").textContent = "Перевіряємо каталог на цьому пристрої…";
      current.onmessage = ({data}) => {
        if (worker === current) finish(data.ok ? "Перевірено записів: " + data.count : "Помилка: " + data.message);
      };
      current.onerror = () => {
        if (worker === current) finish("Помилка запуску локальної перевірки.");
      };
      current.postMessage("verify");
    } catch {
      finish("Браузер не зміг запустити локальну перевірку.");
    }
  });
  function stop() {
    if (worker) finish("Локальну перевірку зупинено.");
  }
  get("verifyStop").addEventListener("click", stop);
  document.addEventListener("visibilitychange", () => { if (document.hidden) stop(); });
  window.addEventListener("pagehide", stop);

  const api = "https://api.github.com/repos/Lubnysash1980/cybra-node";
  const verifier = "f7a2f00602c0994afb371c990a46fab3ad18cc8b";
  const verifierPath = "Lubnysash1980/cybra-node/.github/workflows/independent-verification.yml@" + verifier;
  const jobNames = ["L1 Source and queue", "L2 Executor", "L3 Worker", "L4 Core", "L5 Web menu", "L6 Termux and Task Bar", "L7 Verification verdict"];
  const branch = "feature/neuro-program-creation-20261201";
  const labels = ["Джерела", "Екзек’ютор", "Воркер", "Ядро", "Web UI", "Termux і бар-меню", "Підсумок"];
  async function read(path) {
    const response = await fetch(api + path, {credentials: "omit", cache: "no-store", signal: AbortSignal.timeout(15000)});
    if (!response.ok) throw new Error("GitHub HTTP " + response.status);
    return response.json();
  }
  get("refreshCi").addEventListener("click", async () => {
    get("refreshCi").disabled = true;
    get("ciLayers").replaceChildren();
    get("ciResult").textContent = "Читаємо GitHub Actions…";
    try {
      const head = await read("/commits/" + encodeURIComponent(branch));
      if (!/^[0-9a-f]{40}$/.test(head.sha)) throw new Error("Некоректна версія гілки");
      const list = await read("/actions/workflows/neuro-program-tests.yml/runs?event=push&branch=" +
                              encodeURIComponent(branch) + "&head_sha=" + head.sha + "&per_page=10");
      const latest = list.workflow_runs.find(item => item.head_sha === head.sha && item.head_branch === branch);
      if (!latest) {
        get("ciResult").textContent = head.sha.slice(0, 8) + " · Запуск NEURO для цього коміту відсутній.";
        return;
      }
      const run = await read("/actions/runs/" + latest.id);
      const trusted = run.path === ".github/workflows/neuro-program-tests.yml" && run.event === "push" &&
                      run.head_sha === head.sha && run.head_branch === branch &&
                      run.referenced_workflows?.some(item => item.sha === verifier && item.path === verifierPath);
      if (!trusted) {
        get("ciResult").textContent = head.sha.slice(0, 8) + " · Версію незалежної перевірки не підтверджено.";
        return;
      }
      const jobs = await read("/actions/runs/" + run.id + "/attempts/" + run.run_attempt + "/jobs?per_page=100");
      let passed = 0;
      labels.forEach((label, i) => {
        const number = "L" + (i + 1);
        const matches = jobs.jobs.filter(job => job.name === "independent / " + jobNames[i] && job.run_id === run.id && job.head_sha === head.sha);
        const result = matches.length === 1 ? matches[0].conclusion || matches[0].status : "не підтверджено";
        if (matches.length === 1 && matches[0].status === "completed" && result === "success") passed++;
        const row = document.createElement("li");
        row.textContent = number + " · " + label + " — " + result;
        get("ciLayers").append(row);
      });
      const link = document.createElement("a");
      link.href = "https://github.com/Lubnysash1980/cybra-node/actions/runs/" + run.id;
      link.textContent = "Запуск " + run.id;
      get("ciResult").replaceChildren(head.sha.slice(0, 8) + " · " + passed + "/7 · " + (passed === 7 && run.status === "completed" && run.conclusion === "success" ? "success" : "успіх усіх перевірок не підтверджено") + " · ", link);
    } catch (error) {
      get("ciResult").textContent = "Статус CI недоступний. " + error.message;
    } finally {
      get("refreshCi").disabled = false;
    }
  });
})();
