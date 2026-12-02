// Translated sentences with inline markup: "<b>HT</b>", "<code>[HT] + [NT]</code>".
// The tag names map to render functions, so translators keep the markup where their grammar needs it.
import { Fragment, type ReactNode } from "react";

export type TagRenderers = Record<string, (children: string) => ReactNode>;

export const B = (c: string) => <strong>{c}</strong>;
export const I = (c: string) => <em>{c}</em>;
export const CODE = (c: string) => <code>{c}</code>;

export function rich(text: string, tags: TagRenderers = { b: B, i: I, code: CODE }): ReactNode {
  const out: ReactNode[] = [];
  const re = /<(\w+)>(.*?)<\/\1>/g;
  let last = 0;
  let m: RegExpExecArray | null;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const render = tags[m[1]!];
    out.push(<Fragment key={m.index}>{render ? render(m[2]!) : m[2]}</Fragment>);
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return <>{out}</>;
}
