#!/usr/bin/env node
/**
 * Checks the project against what the App Store and Google Play listings will declare.
 *
 *   npm run check:store              config and code only; publisher inputs are listed as "cần bổ sung"
 *   npm run check:store -- --release also fails while any publisher input is missing (run before `eas build`)
 *
 * It reads the production variant of the Expo config exactly as a store build resolves it.
 */
import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { REQUIRED_SOURCE_MARKERS, TEMPLATE_ASSET_HASHES, evaluate, exitCode } from "./store-checks.mjs";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const release = process.argv.includes("--release");
const read = (file) => readFileSync(path.join(root, file), "utf8");

// The same files Expo reads for a production bundle. Values already in the environment win.
for (const file of [".env.production.local", ".env.local", ".env.production", ".env"]) {
  if (existsSync(path.join(root, file))) process.loadEnvFile(path.join(root, file));
}

const env = { ...process.env };
delete env.APP_VARIANT;
const config = JSON.parse(
  execFileSync("npx", ["expo", "config", "--type", "introspect", "--json"], { cwd: root, env, encoding: "utf8", maxBuffer: 32 * 1024 * 1024 }),
);

const assetHashes = {};
for (const file of Object.keys(TEMPLATE_ASSET_HASHES)) {
  const full = path.join(root, file);
  if (existsSync(full)) assetHashes[file] = createHash("sha256").update(readFileSync(full)).digest("hex");
}

const sources = {};
for (const { file } of REQUIRED_SOURCE_MARKERS) sources[file] = existsSync(path.join(root, file)) ? read(file) : "";

const webLegal = path.resolve(root, "../web/src/lib/legal.ts");
const legalOperator = /export const LEGAL_OPERATOR = "([^"]*)"/.exec(read("src/lib/legal.ts"))?.[1] ?? "";
const findings = evaluate({
  config,
  eas: JSON.parse(read("eas.json")),
  packageJson: JSON.parse(read("package.json")),
  env: process.env,
  assetHashes,
  legalCopiesMatch: existsSync(webLegal) && readFileSync(webLegal).equals(readFileSync(path.join(root, "src/lib/legal.ts"))),
  legalOperator,
  sources,
});

const fails = findings.filter((finding) => finding.level === "fail");
const todos = findings.filter((finding) => finding.level === "todo");

console.log(`TripMind AI ${config.version} · iOS ${config.ios?.bundleIdentifier} · Android ${config.android?.package}`);
if (fails.length === 0) console.log("✔ Cấu hình và mã nguồn khớp với khai báo store.");
for (const finding of fails) console.log(`✖ ${finding.message}`);
if (todos.length > 0) {
  console.log(`\n${release ? "✖ Chưa thể phát hành" : "Cần bổ sung trước khi build bản store"} (${todos.length}):`);
  for (const finding of todos) console.log(`  - ${finding.message}`);
}
if (release && fails.length === 0 && todos.length === 0) console.log("✔ Đủ điều kiện để chạy eas build --profile production.");

process.exit(exitCode(findings, release));
