#!/usr/bin/env node
"use strict";

const fs = require("node:fs");
const path = require("node:path");

const required = [
  "docs/CYBRA_WORK_MAP.md",
  "docs/CYBRA_RECOVERY_INDEX.md",
  "docs/CYBRA_NODE_MAP.md",
  "docs/CYBRA_NODE_INVENTORY.json",
  "docs/CYBRA_CONTRACT_MAP.md",
  "docs/CYBRA_CONTRACT_INVENTORY.json",
  "docs/CYBRA_MODULE_INVENTORY.json",
  "docs/CYBRA_MENU_RECONCILIATION.json",
  "docs/CYBRA_POOL_INTEGRATION_MAP.md",
  "catalog/contracts.json",
  "catalog/README.md"
];
for (const file of required) {
  if (!fs.existsSync(file)) throw new Error("Required mapping file missing: " + file);
}

const readJson = (file) => JSON.parse(fs.readFileSync(file, "utf8"));
const catalog = readJson("catalog/contracts.json");
const nodeMap = readJson("docs/CYBRA_NODE_INVENTORY.json");
const contractMap = readJson("docs/CYBRA_CONTRACT_INVENTORY.json");
const moduleMap = readJson("docs/CYBRA_MODULE_INVENTORY.json");
const menuMap = readJson("docs/CYBRA_MENU_RECONCILIATION.json");

if (!Array.isArray(catalog.items)) throw new Error("catalog.items must be an array");
const catalogIds = catalog.items.map(x => String(x.id));
if (new Set(catalogIds).size !== catalogIds.length) throw new Error("Duplicate catalog IDs");

const typeCounts = catalog.items.reduce((acc, item) => {
  if (!item.id || !item.name || !item.type || !item.status) {
    throw new Error("Catalog record is missing id/name/type/status: " + JSON.stringify(item));
  }
  acc[item.type] = (acc[item.type] || 0) + 1;
  return acc;
}, {});
const expectedTypes = {
  "legacy-menu-action": 163,
  "solidity-source": 14,
  "automation-module": 5
};
for (const [type, count] of Object.entries(expectedTypes)) {
  if (typeCounts[type] !== count) {
    throw new Error("Catalog type count mismatch for " + type + ": expected " + count + ", got " + typeCounts[type]);
  }
}
if (catalog.items.length !== 182 || Number(catalog.targetCount) !== 500) {
  throw new Error("Catalog arithmetic mismatch: expected 182/500, got " + catalog.items.length + "/" + catalog.targetCount);
}

if (!Array.isArray(nodeMap.pm2Ecosystem?.processes) || nodeMap.pm2Ecosystem.processes.length !== 4) {
  throw new Error("Node inventory must contain the 4 mapped PM2 source definitions");
}
if (!Array.isArray(nodeMap.components) || nodeMap.components.length !== 8) {
  throw new Error("Node inventory must contain 8 mapped control-plane components");
}

if (!Array.isArray(contractMap.soliditySources) || contractMap.soliditySources.length !== 14) {
  throw new Error("Contract inventory must contain 14 Solidity sources");
}
if (!Array.isArray(contractMap.testFiles) || contractMap.testFiles.length !== 12) {
  throw new Error("Contract inventory must contain 12 Solidity test files");
}
for (const entry of contractMap.soliditySources) {
  if (!fs.existsSync(entry.path)) throw new Error("Mapped Solidity source missing from checkout: " + entry.path);
}
for (const entry of contractMap.testFiles) {
  if (!fs.existsSync(entry.path)) throw new Error("Mapped Solidity test file missing from checkout: " + entry.path);
}
const ids = contractMap.soliditySources.map(x => x.id);
if (new Set(ids).size !== ids.length) throw new Error("Duplicate Solidity inventory IDs");

if (!Array.isArray(moduleMap.modules) || moduleMap.modules.length !== 84) {
  throw new Error("Module inventory must contain 84 source directories");
}
if (moduleMap.summary?.uniqueNumericIds !== 82) throw new Error("Module numeric ID summary mismatch");
if (menuMap.counts?.legacyCatalogActions !== 163 || menuMap.counts?.currentMenuInventoryRecords !== 146 || menuMap.counts?.idOverlap !== 140 || menuMap.counts?.legacyIdsMissingFromCurrentMenu !== 23 || menuMap.counts?.currentMenuIdsMissingFromLegacyCatalog !== 6) {
  throw new Error("Legacy/current menu reconciliation counts do not match the mapped source data");
}

if (contractMap.integrations?.find(x => x.id === "POOL-V3")?.status !== "read-only-audit-found-on-separate-branch-not-integrated") {
  throw new Error("V3 branch-only audit status missing from contract inventory");
}

const report = {
  catalog: {
    target: catalog.targetCount,
    records: catalog.items.length,
    remaining: Number(catalog.targetCount) - catalog.items.length,
    types: typeCounts,
    duplicateIds: 0
  },
  node: {
    pm2SourceDefinitions: nodeMap.pm2Ecosystem.processes.length,
    mappedComponents: nodeMap.components.length,
    runtimeStatus: "not-queried"
  },
  modules: {
    directories: moduleMap.summary.moduleDirectories,
    uniqueNumericIds: moduleMap.summary.uniqueNumericIds,
    duplicateNumericIds: moduleMap.summary.duplicateNumericIds,
    withTestFiles: moduleMap.summary.modulesWithTestFiles
  },
  menu: menuMap.counts,
  poolMap: "docs/CYBRA_POOL_INTEGRATION_MAP.md",
  contracts: {
    soliditySources: contractMap.soliditySources.length,
    testFiles: contractMap.testFiles.length,
    confirmedDeployments: contractMap.deploymentEvidence?.confirmed ?? null,
    v2: contractMap.integrations?.find(x => x.id === "POOL-V2")?.status ?? "missing",
    v3: contractMap.integrations?.find(x => x.id === "POOL-V3")?.status ?? "missing"
  },
  scope: "static mapping-file validation only; no CYBRA module, PM2 process, RPC endpoint, wallet, or chain transaction was executed"
};
console.log(JSON.stringify(report, null, 2));
