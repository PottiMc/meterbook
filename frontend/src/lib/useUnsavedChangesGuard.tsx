import { useCallback, useEffect, useRef, type ReactNode } from "react";
import { useBlocker, type BlockerFunction } from "react-router";
import { Sheet } from "../components/Sheet";
import { t } from "../i18n";

/**
 * Navigation state that leaves a guarded form without the question, e.g. after it was saved:
 * `navigate("/contracts", { state: LEAVE_WITHOUT_ASKING })`.
 */
export const LEAVE_WITHOUT_ASKING = { leaveWithoutAsking: true } as const;

const skipsGuard = (state: unknown) => !!(state as { leaveWithoutAsking?: boolean } | null)?.leaveWithoutAsking;

/**
 * Protects unsaved edits. While `dirty` is true (or returns true), leaving the page inside the app
 * (links, nav bar, back button) asks first, and closing or reloading the tab triggers the browser's
 * own warning. Changes of only the #hash or ?query stay on the page and are not asked about.
 *
 * Returns the question to render somewhere in the page:
 *   const guard = useUnsavedChangesGuard(dirty);
 *   return <>{guard}…</>;
 */
export function useUnsavedChangesGuard(dirty: boolean | (() => boolean)): ReactNode {
  const dirtyRef = useRef(dirty);
  dirtyRef.current = dirty;
  const isDirty = () => (typeof dirtyRef.current === "function" ? dirtyRef.current() : dirtyRef.current);

  const shouldBlock = useCallback<BlockerFunction>(
    ({ currentLocation, nextLocation }) =>
      currentLocation.pathname !== nextLocation.pathname && !skipsGuard(nextLocation.state) && isDirty(),
    [],
  );
  const blocker = useBlocker(shouldBlock);

  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (!isDirty()) return;
      e.preventDefault();
      e.returnValue = ""; // older browsers only show the warning with a returnValue
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, []);

  const stay = () => blocker.reset?.();
  return (
    <Sheet
      open={blocker.state === "blocked"}
      onClose={stay}
      title={t("common.unsaved.title")}
      footer={
        <div className="form-actions">
          <button type="button" className="btn btn-danger-ghost" onClick={() => blocker.proceed?.()}>
            {t("common.unsaved.leave")}
          </button>
          <button type="button" className="btn btn-primary" onClick={stay} autoFocus>
            {t("common.unsaved.stay")}
          </button>
        </div>
      }
    >
      <p>{t("common.unsaved.text")}</p>
    </Sheet>
  );
}
