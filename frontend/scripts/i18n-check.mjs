#!/usr/bin/env node
// Checks the translations in src/i18n/locales/<lang>/<namespace>.json against German (de):
//  - every language has exactly the namespaces and keys of de (no missing, no extra keys)
//  - values are non-empty strings with balanced braces
//  - the same ICU arguments ({name}, {n, plural, …}) as the German text
//  - "a|b|c" lists (month names, weekdays) have as many items as in German
// Exit code 1 on any problem. Usage: pnpm i18n:check

import { readdirSync, readFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..", "src", "i18n", "locales");
const SOURCE = "de";
const LANGS = ["de", "en", "fr", "it", "es", "pt", "pl", "sv", "da", "nb", "nl"];

const problems = [];
const report = (msg) => problems.push(msg);

/** Argument names of an ICU-like template (mirrors src/i18n/icu.ts); throws on bad syntax. */
function args(src) {
  let i = 0;
  const names = new Set();
  function nodes(depth) {
    while (i < src.length) {
      const ch = src[i];
      if (ch === "}") {
        if (depth === 0) throw new Error(`unbalanced "}" at ${i}`);
        return;
      }
      if (ch === "{") {
        i++;
        argument(depth);
      } else i++;
    }
    if (depth > 0) throw new Error("missing \"}\"");
  }
  function word() {
    const start = i;
    while (i < src.length && !/[,{}]/.test(src[i])) i++;
    return src.slice(start, i).trim();
  }
  function argument(depth) {
    const name = word();
    if (!/^[A-Za-z_][\w]*$/.test(name)) throw new Error(`bad argument name "${name}"`);
    names.add(name);
    if (src[i] === "}") return void i++;
    if (src[i] !== ",") throw new Error(`expected "," after ${name}`);
    i++;
    const type = word();
    if (src[i] === "}") return void i++;
    i++;
    if (type !== "plural" && type !== "select") {
      word();
      if (src[i] !== "}") throw new Error(`expected "}" after ${name}`);
      return void i++;
    }
    const keys = [];
    for (;;) {
      while (i < src.length && /\s/.test(src[i])) i++;
      if (i >= src.length) throw new Error(`unterminated ${type}`);
      if (src[i] === "}") break;
      const start = i;
      while (i < src.length && src[i] !== "{" && !/\s/.test(src[i])) i++;
      keys.push(src.slice(start, i));
      while (i < src.length && src[i] !== "{") i++;
      i++;
      nodes(depth + 1);
      i++;
    }
    i++;
    if (!keys.includes("other")) throw new Error(`${type} of "${name}" lacks "other"`);
  }
  nodes(0);
  return [...names].sort().join(",");
}

function readJson(file) {
  try {
    const data = JSON.parse(readFileSync(file, "utf8"));
    if (!data || typeof data !== "object" || Array.isArray(data)) throw new Error("not an object");
    return data;
  } catch (e) {
    report(`${file}: ${e.message}`);
    return null;
  }
}

const nsFiles = (lang) =>
  existsSync(join(root, lang)) ? readdirSync(join(root, lang)).filter((f) => f.endsWith(".json")).sort() : [];

const source = {};
for (const f of nsFiles(SOURCE)) source[f] = readJson(join(root, SOURCE, f)) ?? {};

let keyCount = 0;
for (const [f, entries] of Object.entries(source)) {
  for (const [k, v] of Object.entries(entries)) {
    keyCount++;
    if (typeof v !== "string" || !v.trim()) report(`de/${f}: "${k}" is empty or not a string`);
  }
}

for (const lang of LANGS) {
  const files = nsFiles(lang);
  if (!existsSync(join(root, lang, "index.ts"))) report(`${lang}: index.ts missing`);
  for (const f of files) if (!(f in source)) report(`${lang}/${f}: namespace does not exist in de`);
  for (const [f, deEntries] of Object.entries(source)) {
    if (!files.includes(f)) {
      report(`${lang}/${f}: file missing`);
      continue;
    }
    const entries = lang === SOURCE ? deEntries : readJson(join(root, lang, f));
    if (!entries) continue;
    for (const k of Object.keys(deEntries)) if (!(k in entries)) report(`${lang}/${f}: missing key "${k}"`);
    for (const [k, v] of Object.entries(entries)) {
      if (!(k in deEntries)) {
        report(`${lang}/${f}: extra key "${k}"`);
        continue;
      }
      if (typeof v !== "string" || !v.trim()) {
        report(`${lang}/${f}: "${k}" is empty or not a string`);
        continue;
      }
      let a;
      let b;
      try {
        a = args(deEntries[k]);
      } catch (e) {
        if (lang === SOURCE) report(`de/${f}: "${k}": ${e.message}`);
        continue;
      }
      try {
        b = args(v);
      } catch (e) {
        report(`${lang}/${f}: "${k}": ${e.message}`);
        continue;
      }
      if (a !== b) report(`${lang}/${f}: "${k}" uses arguments {${b}} instead of {${a}}`);
      const pipes = deEntries[k].split("|").length;
      if (pipes > 2 && v.split("|").length !== pipes) report(`${lang}/${f}: "${k}" needs ${pipes} "|"-separated items`);
    }
  }
}

if (problems.length) {
  console.error(problems.join("\n"));
  console.error(`\ni18n:check failed: ${problems.length} problem(s).`);
  process.exit(1);
}
console.log(`i18n:check ok: ${LANGS.length} languages, ${Object.keys(source).length} namespaces, ${keyCount} keys each.`);
