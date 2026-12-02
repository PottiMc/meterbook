/**
 * Scroll anchoring for browsers without it (Safari, the iOS Home Assistant app).
 *
 * A page loads in parts (statistics, model, heatmap, …). When a part above the visible area
 * arrives while the user scrolls down, the content in view would be pushed down: the view
 * "jumps". Chrome and Firefox keep the content in place by themselves (CSS scroll anchoring);
 * here the same is done by hand: remember the element at the top of the viewport and, when
 * the page changes size, scroll by as much as that element moved.
 */

const CONTAINER = "main.content";

/** Element under the top edge of the viewport, below sticky/fixed bars. */
function hitTop(container: Element): Element | null {
  const box = container.getBoundingClientRect();
  const x = Math.min(Math.max(box.left + box.width / 2, 0), window.innerWidth - 1);
  let y = Math.max(box.top, 0) + 1;
  for (let i = 0; i < 4; i++) {
    const el = document.elementFromPoint(x, y);
    if (!el) return null;
    let bar: Element | null = null;
    for (let p: Element | null = el; p && p !== document.body; p = p.parentElement) {
      const pos = getComputedStyle(p).position;
      if (pos === "fixed" || pos === "sticky") {
        bar = p;
        break;
      }
    }
    if (!bar) return el;
    y = bar.getBoundingClientRect().bottom + 1;
    if (y >= window.innerHeight) return null;
  }
  return null;
}

interface Anchor {
  el: Element;
  top: number;
}

export function installScrollAnchoring(): void {
  if (typeof window === "undefined" || typeof ResizeObserver === "undefined") return;
  if (typeof CSS !== "undefined" && CSS.supports?.("overflow-anchor", "auto")) return;

  // the element at the top and its ancestors inside the page, deepest first: the deepest one may
  // be replaced by new content (skeleton → card), then an ancestor that stays serves as anchor
  let chain: Anchor[] = [];

  const record = () => {
    chain = [];
    const container = document.querySelector(CONTAINER);
    if (!container || window.scrollY <= 0) return;
    for (let el = hitTop(container); el && el !== container && container.contains(el); el = el.parentElement) {
      // the page element itself changes with every route: not an anchor
      if (el.parentElement === container) break;
      chain.push({ el, top: el.getBoundingClientRect().top });
    }
  };

  const adjust = () => {
    const a = chain.find((c) => c.el.isConnected);
    if (!a) return;
    const delta = a.el.getBoundingClientRect().top - a.top;
    if (Math.abs(delta) >= 1) window.scrollBy(0, delta);
    record();
  };

  window.addEventListener("scroll", record, { passive: true });
  window.addEventListener("resize", record, { passive: true });
  // a size change of the app is new or removed content; observed after layout, before paint
  const observer = new ResizeObserver(adjust);
  const start = () => {
    const root = document.getElementById("root");
    if (root) observer.observe(root);
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start, { once: true });
  else start();
}
