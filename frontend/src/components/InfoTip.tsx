import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { t } from "../i18n";
import { Icon } from "./Icon";

/**
 * Small (i) next to a value: a tap or click opens a short explanation of what the value is and how it is
 * worked out. Works the same on phones (no hover there): opens on tap, closes on a tap outside or Esc
 * and follows its (i) while the page scrolls. The bubble is placed in the body, so cards with overflow or transforms do not clip it.
 */
export function InfoTip({ title, children, label }: { title?: string; children: ReactNode; label?: string }) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ top: number; left: number; above: boolean } | null>(null);
  // bumped on scroll and resize: the bubble follows its (i) instead of closing (a tap can scroll a little)
  const [tick, setTick] = useState(0);
  const btn = useRef<HTMLButtonElement>(null);
  const pop = useRef<HTMLDivElement>(null);
  const id = useId();

  useLayoutEffect(() => {
    if (!open || !btn.current) return;
    const r = btn.current.getBoundingClientRect();
    const width = Math.min(320, window.innerWidth - 16);
    const left = Math.max(8, Math.min(r.left + r.width / 2 - width / 2, window.innerWidth - width - 8));
    const height = pop.current?.offsetHeight ?? 0;
    const above = r.bottom + 8 + height > window.innerHeight - 8 && r.top - 8 - height > 8;
    setPos({ top: above ? r.top - 8 - height : r.bottom + 8, left, above });
  }, [open, tick]);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      const target = e.target as Node;
      if (!pop.current?.contains(target) && !btn.current?.contains(target)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        btn.current?.focus();
      }
    };
    const follow = () => setTick((n) => n + 1);
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    window.addEventListener("scroll", follow, true);
    window.addEventListener("resize", follow);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("scroll", follow, true);
      window.removeEventListener("resize", follow);
    };
  }, [open]);

  return (
    <>
      <button
        ref={btn}
        type="button"
        className={`infotip-btn ${open ? "is-open" : ""}`}
        aria-label={label ?? (title ? t("common.info_about", { what: title }) : t("common.info"))}
        aria-expanded={open}
        aria-controls={open ? id : undefined}
        onClick={(e) => {
          // the (i) often sits inside a clickable row: do not open or close that too
          e.stopPropagation();
          e.preventDefault();
          setOpen((o) => !o);
          setPos(null);
        }}
      >
        <Icon name="info" size={14} />
      </button>
      {open &&
        createPortal(
          <div
            ref={pop}
            id={id}
            role="tooltip"
            className={`infotip-pop ${pos?.above ? "is-above" : ""}`}
            style={pos ? { top: pos.top, left: pos.left } : { top: -9999, left: 0 }}
          >
            {title && <p className="infotip-title">{title}</p>}
            <div className="infotip-body">{children}</div>
          </div>,
          document.body,
        )}
    </>
  );
}

/** One line of a calculation in a tip: label on the left, amount on the right. */
export function TipRow({ label, value, strong, muted }: { label: ReactNode; value: ReactNode; strong?: boolean; muted?: boolean }) {
  return (
    <div className={`infotip-row ${strong ? "is-strong" : ""} ${muted ? "is-muted" : ""}`}>
      <span>{label}</span>
      <span>{value}</span>
    </div>
  );
}
