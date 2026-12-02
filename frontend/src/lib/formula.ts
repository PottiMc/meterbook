// Client-side reading of virtual-meter formulas ("[2] - [5]", "[7] / [5]").
// Mirrors backend/src/meterbook/domain/formula.py closely enough for a live preview:
// tokens for display, the referenced meters, whether the formula is linear (behaves like a
// normal meter with costs and forecast) or a ratio, and (translated) error messages.
// The server stays the authority; its 422 messages are shown next to the editor.

import { t as tr } from "../i18n";

export type FormulaToken =
  | { type: "ref"; id: number; text: string }
  | { type: "num"; value: number; text: string }
  | { type: "op"; op: "+" | "-" | "*" | "/"; text: string }
  | { type: "paren"; open: boolean; text: string }
  | { type: "bad"; text: string };

type Node =
  | { t: "ref"; id: number }
  | { t: "num"; v: number }
  | { t: "neg"; e: Node }
  | { t: "bin"; op: "+" | "-" | "*" | "/"; l: Node; r: Node };

export interface FormulaInfo {
  tokens: FormulaToken[];
  references: number[];
  /** null while the formula can't be parsed */
  linear: boolean | null;
  error: string | null;
}

const PRETTY: Record<string, string> = { "-": "−", "*": "×", "/": "÷" };
export const prettyOp = (op: string) => PRETTY[op] ?? op;

/** Typographic operators (as shown in the preview or pasted) back to ASCII for the server. */
export function normalizeFormula(text: string): string {
  return text.replace(/[−–]/g, "-").replace(/[×·]/g, "*").replace(/[÷:]/g, "/");
}

export function tokenize(text: string): FormulaToken[] {
  const tokens: FormulaToken[] = [];
  const s = normalizeFormula(text);
  let i = 0;
  while (i < s.length) {
    const c = s[i]!;
    if (/\s/.test(c)) {
      i++;
      continue;
    }
    const ref = /^\[\s*(\d+)\s*\]/.exec(s.slice(i));
    if (ref) {
      tokens.push({ type: "ref", id: Number(ref[1]), text: ref[0] });
      i += ref[0].length;
      continue;
    }
    const num = /^(\d+(?:\.\d*)?|\.\d+)(?:,\d+)?/.exec(s.slice(i));
    if (num) {
      if (num[0].includes(",")) tokens.push({ type: "bad", text: num[0] });
      else tokens.push({ type: "num", value: Number(num[0]), text: num[0] });
      i += num[0].length;
      continue;
    }
    if (c === "+" || c === "-" || c === "*" || c === "/") {
      tokens.push({ type: "op", op: c, text: c });
      i++;
      continue;
    }
    if (c === "(" || c === ")") {
      tokens.push({ type: "paren", open: c === "(", text: c });
      i++;
      continue;
    }
    // unknown character: swallow up to the next space/operator so the preview stays readable
    const bad = /^[^\s+\-*/()[\]]+|^./.exec(s.slice(i))![0];
    tokens.push({ type: "bad", text: bad });
    i += bad.length;
  }
  return tokens;
}

class ParseError extends Error {}

function parse(tokens: FormulaToken[]): Node {
  let pos = 0;
  const peek = () => tokens[pos];
  const expr = (): Node => {
    let left = term();
    for (let t = peek(); t?.type === "op" && (t.op === "+" || t.op === "-"); t = peek()) {
      pos++;
      left = { t: "bin", op: t.op, l: left, r: term() };
    }
    return left;
  };
  const term = (): Node => {
    let left = unary();
    for (let t = peek(); t?.type === "op" && (t.op === "*" || t.op === "/"); t = peek()) {
      pos++;
      left = { t: "bin", op: t.op, l: left, r: unary() };
    }
    return left;
  };
  const unary = (): Node => {
    const t = peek();
    if (t?.type === "op" && (t.op === "+" || t.op === "-")) {
      pos++;
      const e = unary();
      return t.op === "-" ? { t: "neg", e } : e;
    }
    return atom();
  };
  const atom = (): Node => {
    const t = peek();
    if (!t) throw new ParseError(tr("meter.formula.error.ends_early"));
    pos++;
    if (t.type === "ref") return { t: "ref", id: t.id };
    if (t.type === "num") return { t: "num", v: t.value };
    if (t.type === "paren" && t.open) {
      const e = expr();
      const close = peek();
      if (close?.type !== "paren" || close.open) throw new ParseError(tr("meter.formula.error.unclosed"));
      pos++;
      return e;
    }
    if (t.type === "bad") {
      throw new ParseError(
        t.text.includes(",") ? tr("meter.formula.error.decimal_point") : tr("meter.formula.error.not_allowed", { text: t.text }),
      );
    }
    throw new ParseError(tr("meter.formula.error.unexpected", { text: t.text }));
  };
  const tree = expr();
  if (pos < tokens.length) {
    const t = tokens[pos]!;
    if (t.type === "bad") atom(); // throws the specific message
    throw new ParseError(
      t.type === "paren" && !t.open ? tr("meter.formula.error.too_many_closing") : tr("meter.formula.error.unexpected", { text: t.text }),
    );
  }
  return tree;
}

const hasRef = (n: Node): boolean =>
  n.t === "ref" ? true : n.t === "num" ? false : n.t === "neg" ? hasRef(n.e) : hasRef(n.l) || hasRef(n.r);

function linear(n: Node): boolean {
  if (n.t === "bin") {
    if (n.op === "+" || n.op === "-") return linear(n.l) && linear(n.r);
    if (n.op === "*") return !(hasRef(n.l) && hasRef(n.r)) && linear(n.l) && linear(n.r);
    return !hasRef(n.r) && linear(n.l);
  }
  if (n.t === "neg") return linear(n.e);
  return true;
}

/** Value with every meter set to 0 – a linear formula must not add a constant. */
function constant(n: Node): number {
  switch (n.t) {
    case "ref":
      return 0;
    case "num":
      return n.v;
    case "neg":
      return -constant(n.e);
    case "bin": {
      const l = constant(n.l);
      const r = constant(n.r);
      if (n.op === "+") return l + r;
      if (n.op === "-") return l - r;
      if (n.op === "*") return l * r;
      return r === 0 ? 0 : l / r;
    }
  }
}

export function analyzeFormula(text: string): FormulaInfo {
  const tokens = tokenize(text);
  const references = [...new Set(tokens.flatMap((t) => (t.type === "ref" ? [t.id] : [])))];
  if (tokens.length === 0) return { tokens, references, linear: null, error: null };
  try {
    const tree = parse(tokens);
    if (references.length === 0)
      return { tokens, references, linear: null, error: tr("meter.formula.error.no_meter") };
    const lin = linear(tree);
    if (lin && Math.abs(constant(tree)) > 1e-12)
      return { tokens, references, linear: lin, error: tr("meter.formula.error.constant") };
    return { tokens, references, linear: lin, error: null };
  } catch (e) {
    return { tokens, references, linear: null, error: e instanceof ParseError ? e.message : tr("meter.formula.error.unreadable") };
  }
}

/** True for a ratio formula (no costs, values are not additive). */
export const isRatioFormula = (formula: string | null | undefined): boolean =>
  !!formula && analyzeFormula(formula).linear === false;

/** "[2] - [5]" -> "Electricity meter − Heat pump" */
export function describeFormula(formula: string, nameOf: (id: number) => string | undefined): string {
  return tokenize(formula)
    .map((t) => (t.type === "ref" ? (nameOf(t.id) ?? `#${t.id}`) : t.type === "op" ? prettyOp(t.op) : t.text))
    .join(" ")
    .replace(/\( /g, "(")
    .replace(/ \)/g, ")");
}
