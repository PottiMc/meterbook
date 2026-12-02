// A small ICU MessageFormat subset, enough for the app's texts:
//   {name}                              plain value
//   {n, number}  {n, number, 1}         locale number (optional max. fraction digits)
//   {n, integer}                        locale number without decimals
//   {n, money}                          amount in the currency given as param "currency" (else EUR)
//   {d, date}  {d, datetime}  {d, daymonth}   ISO date (time) in the locale's order
//   {d, time}                           clock time of an ISO datetime (with offset: local time)
//   {m, pad2}                           zero-padded to two digits ("01")
//   {n, plural, =0 {…} one {# day} other {# days}}   Intl.PluralRules; "#" = formatted n
//   {k, select, water {…} other {…}}
// Apostrophes are plain text (no ICU quoting), so French/Italian texts need no escaping.

import { fmtDate, fmtDateTime, fmtDayMonth, fmtMoney, fmtNumber, fmtTime } from "../lib/format";
import { currentLocale } from "./state";

export type Params = Record<string, unknown>;

type Node =
  | string
  | { hash: true }
  | { arg: string; type?: string; style?: string; options?: Record<string, Node[]> };

const cache = new Map<string, Node[]>();

function parse(src: string): Node[] {
  let i = 0;

  function nodes(inPlural: boolean): Node[] {
    const out: Node[] = [];
    let text = "";
    const flush = () => {
      if (text) out.push(text);
      text = "";
    };
    while (i < src.length) {
      const ch = src[i]!;
      if (ch === "}") break;
      if (ch === "#" && inPlural) {
        flush();
        out.push({ hash: true });
        i++;
      } else if (ch === "{") {
        flush();
        i++;
        out.push(argument());
      } else {
        text += ch;
        i++;
      }
    }
    flush();
    return out;
  }

  function word(): string {
    const start = i;
    while (i < src.length && !/[,{}]/.test(src[i]!)) i++;
    return src.slice(start, i).trim();
  }

  function argument(): Node {
    const arg = word();
    if (src[i] === "}") {
      i++;
      return { arg };
    }
    i++; // ","
    const type = word();
    if (src[i] === "}") {
      i++;
      return { arg, type };
    }
    i++; // ","
    if (type !== "plural" && type !== "select") {
      const style = word();
      i++; // "}"
      return { arg, type, style };
    }
    const options: Record<string, Node[]> = {};
    for (;;) {
      while (i < src.length && /\s/.test(src[i]!)) i++;
      if (i >= src.length || src[i] === "}") break;
      const start = i;
      while (i < src.length && src[i] !== "{" && !/\s/.test(src[i]!)) i++;
      const key = src.slice(start, i);
      while (i < src.length && src[i] !== "{") i++;
      i++; // "{"
      options[key] = nodes(type === "plural");
      i++; // "}"
    }
    i++; // closing "}"
    return { arg, type, options };
  }

  return nodes(false);
}

const pluralCache = new Map<string, Intl.PluralRules>();
function pluralRule(n: number): string {
  const loc = currentLocale();
  let pr = pluralCache.get(loc);
  if (!pr) {
    pr = new Intl.PluralRules(loc);
    pluralCache.set(loc, pr);
  }
  return pr.select(n);
}

function num(v: unknown): number {
  return typeof v === "number" ? v : Number(v);
}

function render(nodes: Node[], params: Params, hash: number | null): string {
  let out = "";
  for (const node of nodes) {
    if (typeof node === "string") {
      out += node;
    } else if ("hash" in node) {
      out += hash === null ? "#" : fmtNumber(hash, 2);
    } else {
      const v = params[node.arg];
      switch (node.type) {
        case undefined:
          out += v === null || v === undefined ? "" : String(v);
          break;
        case "number":
          out += fmtNumber(num(v), node.style ? Number(node.style) : 2);
          break;
        case "integer":
          out += fmtNumber(num(v), 0);
          break;
        case "money":
          out += fmtMoney(num(v), typeof params.currency === "string" && params.currency ? params.currency : undefined);
          break;
        case "date":
          out += fmtDate(typeof v === "string" ? v : null);
          break;
        case "datetime":
          out += fmtDateTime(typeof v === "string" ? v : null);
          break;
        case "time":
          out += typeof v === "string" ? fmtTime(v) : "";
          break;
        case "pad2":
          out += String(v ?? "").padStart(2, "0");
          break;
        case "daymonth":
          out += fmtDayMonth(typeof v === "string" ? v : null);
          break;
        case "plural": {
          const n = num(v);
          const opts = node.options ?? {};
          const branch = opts[`=${n}`] ?? opts[pluralRule(n)] ?? opts.other ?? [];
          out += render(branch, params, n);
          break;
        }
        case "select": {
          const opts = node.options ?? {};
          out += render(opts[String(v)] ?? opts.other ?? [], params, hash);
          break;
        }
        default:
          out += v === null || v === undefined ? "" : String(v);
      }
    }
  }
  return out;
}

/** Fill an ICU-like template with params (locale from the active language). */
export function formatMessage(template: string, params?: Params): string {
  if (!params && !template.includes("{")) return template;
  let ast = cache.get(template);
  if (!ast) {
    ast = parse(template);
    cache.set(template, ast);
  }
  return render(ast, params ?? {}, null);
}

/** Argument names a template uses (for the consistency check). */
export function templateArgs(template: string): string[] {
  const names = new Set<string>();
  const walk = (ns: Node[]) => {
    for (const n of ns) {
      if (typeof n === "string" || "hash" in n) continue;
      names.add(n.arg);
      for (const branch of Object.values(n.options ?? {})) walk(branch);
    }
  };
  walk(parse(template));
  return [...names].sort();
}
