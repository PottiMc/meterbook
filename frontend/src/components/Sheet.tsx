import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Icon } from "./Icon";
import { t } from "../i18n";

/** Lets the page scroll again, unless another sheet or a full-screen form is still open underneath. */
function unlockScroll() {
  if (!document.querySelector("dialog.sheet[open], .fullsheet")) document.documentElement.classList.remove("has-modal");
}

/**
 * Modal sheet on a native <dialog> (focus trap, Esc and backdrop for free): slides up from the
 * bottom on phones, a centred dialog from 768 px on. Content is only mounted while open, so
 * forms inside start fresh every time.
 */
export function Sheet({
  open,
  onClose,
  title,
  subtitle,
  children,
  footer,
  wide = false,
  full = false,
}: {
  open: boolean;
  onClose: () => void;
  title: ReactNode;
  subtitle?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean;
  /** full screen on phones (long forms) */
  full?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const downOnBackdrop = useRef(false);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) {
      d.showModal();
      document.documentElement.classList.add("has-modal");
    } else if (!open && d.open) {
      d.close();
    }
    if (!open) unlockScroll();
    return unlockScroll;
  }, [open]);

  return (
    <dialog
      ref={ref}
      className={`sheet ${wide ? "sheet-wide" : ""} ${full ? "sheet-full" : ""}`}
      aria-labelledby={titleId}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onPointerDown={(e) => {
        downOnBackdrop.current = e.target === ref.current;
      }}
      onClick={(e) => {
        // a click on the dialog element itself is a click on the backdrop – but only if it also
        // started there: selecting text in a field and releasing outside must not close the sheet
        if (e.target === ref.current && downOnBackdrop.current) onClose();
        downOnBackdrop.current = false;
      }}
    >
      {open && (
        <div className="sheet-inner">
          <span className="sheet-grip" aria-hidden="true" />
          <header className="sheet-head">
            <div className="sheet-title">
              <h2 id={titleId}>{title}</h2>
              {subtitle && <p className="muted small">{subtitle}</p>}
            </div>
            <button type="button" className="icon-btn" onClick={onClose} aria-label={t("common.close")}>
              <Icon name="close" size={20} />
            </button>
          </header>
          <div className="sheet-body">{children}</div>
          {footer && <footer className="sheet-foot">{footer}</footer>}
        </div>
      )}
    </dialog>
  );
}

/** Small popover menu (⋯): closes on outside click, Esc and item click. */
export function Menu({
  label,
  icon = "more",
  children,
  buttonClass = "icon-btn",
  buttonContent,
  align = "end",
}: {
  label: string;
  icon?: string;
  children: ReactNode;
  buttonClass?: string;
  buttonContent?: ReactNode;
  align?: "start" | "end";
}) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);
  return (
    <div className="menu" ref={ref}>
      <button
        type="button"
        className={buttonClass}
        aria-label={label}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
      >
        {buttonContent ?? <Icon name={icon} size={22} />}
      </button>
      {open && (
        <div className={`menu-pop align-${align}`} role="menu" onClick={() => setOpen(false)}>
          {children}
        </div>
      )}
    </div>
  );
}
