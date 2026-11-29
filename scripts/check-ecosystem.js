"use strict";

const fs = require("node:fs");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
const ecosystemPath = path.join(root, "ecosystem.config.js");
const source = fs.readFileSync(ecosystemPath, "utf8");

const names = [...source.matchAll(/name:\s*['"]([^'"]+)['"]/g)].map(m => m[1]);
const duplicates = names.filter((name, i) => names.indexOf(name) !== i);
if (duplicates.length) {
  console.error("Duplicate PM2 app names:", [...new Set(duplicates)].join(", "));
  process.exitCode = 1;
}

const scripts = [...source.matchAll(/script:\s*`\$\{CYBRA\}\/([^`]+)`/g)].map(m => m[1]);
if (!scripts.length) {
  console.error("No CYBRA script entries found in ecosystem.config.js");
  process.exitCode = 1;
}

for (const relative of scripts) {
  const target = path.resolve(root, relative);
  if (!target.startsWith(root + path.sep) || !fs.existsSync(target) || !fs.statSync(target).isFile()) {
    console.error("MISSING PM2 ENTRYPOINT:", relative);
    process.exitCode = 1;
  } else {
    console.log("OK PM2 ENTRYPOINT:", relative);
  }
}

if (process.exitCode) {
  console.error("CYBRA ecosystem preflight FAILED");
} else {
  console.log("CYBRA ecosystem preflight PASSED:", scripts.length, "entrypoints");
}
