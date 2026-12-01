"use strict";

self.onmessage = async () => {
  try {
    const files = await Promise.all(["contracts.json", "neuro_creation_queue.json"].map(async name => {
      const response = await fetch(new URL(name, self.location.href), {cache: "no-cache"});
      if (!response.ok) throw new Error("Не вдалося завантажити " + name);
      return response.json();
    }));
    const items = files[0].items;
    const tasks = files[1].tasks;
    if (!Array.isArray(items) || !items.length || !Array.isArray(tasks)) throw new Error("Неповний каталог або черга");
    const entries = new Map(items.map(item => [item.id, item]));
    const seen = new Set();
    for (const task of tasks) {
      const entry = entries.get(task.catalogId);
      if (!entry || seen.has(task.catalogId) || task.autoApply !== false ||
          task.id !== "NEURO-CATALOG-" + task.catalogId || task.name !== entry.name || task.type !== entry.type) {
        throw new Error("Черга не відповідає каталогу");
      }
      seen.add(task.catalogId);
    }
    if (entries.size !== items.length || seen.size !== entries.size) throw new Error("Дублі або пропущені записи");
    self.postMessage({ok: true, count: seen.size});
  } catch (error) {
    self.postMessage({ok: false, message: error.message});
  }
};
