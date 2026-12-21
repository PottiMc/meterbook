import { useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useReviewList } from "../api/hooks";
import { assetUrl } from "../lib/base";
import { useCurrentProperty } from "../lib/property";
import { t, type TKey } from "../i18n";
import { IntegrityBanner } from "./IntegrityBanner";
import { AiNoticeBanner } from "./Language";
import { Icon } from "./Icon";
import { Sheet } from "./Sheet";

export interface NavItem {
  to: string;
  /** translated at render time: t(labelKey) */
  labelKey: TKey;
  icon: string;
  /** path prefixes that mark this entry active */
  match: string[];
  subKey?: TKey;
}

export const MAIN_NAV: NavItem[] = [
  { to: "/", labelKey: "app.nav.overview", icon: "dashboard", match: [] },
  { to: "/analysis", labelKey: "app.nav.analysis", icon: "bars", match: ["/analysis", "/meters"] },
  { to: "/contracts", labelKey: "app.nav.contracts", icon: "contract", match: ["/contracts"] },
];

export const MORE_NAV: NavItem[] = [
  { to: "/property", labelKey: "app.nav.property", icon: "building", match: ["/property"], subKey: "app.nav.property_sub" },
  { to: "/household", labelKey: "app.nav.household", icon: "heat_pump", match: ["/household"], subKey: "app.nav.household_sub" },
  { to: "/exceptions", labelKey: "app.nav.exceptions", icon: "calendar", match: ["/exceptions"], subKey: "app.nav.exceptions_sub" },
  { to: "/import", labelKey: "app.nav.import", icon: "upload", match: ["/import"], subKey: "app.nav.import_sub" },
  { to: "/review", labelKey: "app.nav.review", icon: "review", match: ["/review"], subKey: "app.nav.review_sub" },
  { to: "/home-assistant", labelKey: "app.nav.ha", icon: "ha", match: ["/home-assistant"], subKey: "app.nav.ha_sub" },
  { to: "/settings", labelKey: "app.nav.settings", icon: "settings", match: ["/settings"], subKey: "app.nav.settings_sub" },
  { to: "/backup", labelKey: "backup.nav", icon: "history", match: ["/backup"], subKey: "backup.nav_sub" },
];

const MORE_TAB: NavItem = { to: "/more", labelKey: "app.nav.more", icon: "more", match: ["/more", ...MORE_NAV.flatMap((n) => n.match)] };

function isActive(item: NavItem, path: string): boolean {
  if (item.to === "/") return path === "/";
  return item.match.some((m) => path === m || path.startsWith(`${m}/`));
}

export function useReviewCount(): number {
  const { current } = useCurrentProperty();
  const { data } = useReviewList(current?.id);
  return data?.length ?? 0;
}

function CountBadge({ n, label }: { n: number; label: string }) {
  if (n <= 0) return null;
  return (
    <span className="nav-badge" aria-label={label}>
      {n > 99 ? "99+" : n}
    </span>
  );
}

/** Bottom sheet / dialog listing all properties. */
function PropertySheet({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { properties, current, select } = useCurrentProperty();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  return (
    <Sheet open={open} onClose={onClose} title={t("app.property_sheet.title")}>
      <ul className="pick-list">
        {properties.map((p) => (
          <li key={p.id}>
            <button
              type="button"
              className={`pick-row ${p.id === current?.id ? "is-current" : ""}`}
              aria-current={p.id === current?.id ? "true" : undefined}
              onClick={() => {
                select(p.id);
                onClose();
                // a meter or contract page belongs to the old property: go to the same section of the new one
                if (p.id !== current?.id) {
                  if (/^\/meters\//.test(pathname)) navigate("/analysis");
                  else if (/^\/contracts\/\d/.test(pathname)) navigate("/contracts");
                }
              }}
            >
              <span className="pick-icon">
                <Icon name="home" size={20} />
              </span>
              <span className="pick-text">{p.title}</span>
              {p.id === current?.id && <Icon name="check" size={20} className="pick-check" />}
            </button>
          </li>
        ))}
        <li>
          <button
            type="button"
            className="pick-row"
            onClick={() => {
              onClose();
              navigate("/property/new");
            }}
          >
            <span className="pick-icon is-add">
              <Icon name="plus" size={20} />
            </span>
            <span className="pick-text">{t("app.property_sheet.new")}</span>
          </button>
        </li>
      </ul>
    </Sheet>
  );
}

function PropertyButton({ onOpen, className }: { onOpen: () => void; className: string }) {
  const { current, properties } = useCurrentProperty();
  return (
    <button type="button" className={className} onClick={onOpen} aria-label={current ? t("app.property_button.aria", { title: current.title }) : t("app.property_button.aria_none")}>
      <span className="prop-icon">
        <Icon name="home" size={16} />
      </span>
      <span className="prop-text">
        <span className="prop-over" aria-hidden="true">{t("app.nav.property")}</span>
        <span className="prop-name">{current?.title ?? t("app.property_button.none")}</span>
      </span>
      {properties.length > 0 && <Icon name="chevronDown" size={16} className="prop-chevron" />}
    </button>
  );
}

export function Layout() {
  const reviewCount = useReviewCount();
  const reviewLabel = t("app.review_count", { n: reviewCount });
  const { pathname } = useLocation();
  const [switcher, setSwitcher] = useState(false);

  return (
    <div className="shell">
      <aside className="sidebar">
        <Link to="/" className="logo">
          <img src={assetUrl("icon.svg")} alt="" width={28} height={28} />
          <span>Meterbook</span>
        </Link>
        <PropertyButton className="prop-btn prop-btn-side" onOpen={() => setSwitcher(true)} />
        <nav className="side-nav" aria-label={t("app.nav.aria_main")}>
          {MAIN_NAV.map((n) => (
            <Link key={n.to} to={n.to} className={`side-link ${isActive(n, pathname) ? "active" : ""}`} aria-current={isActive(n, pathname) ? "page" : undefined}>
              <Icon name={n.icon} />
              <span>{t(n.labelKey)}</span>
            </Link>
          ))}
          <span className="side-label">{t("app.nav.more")}</span>
          {MORE_NAV.map((n) => (
            <Link key={n.to} to={n.to} className={`side-link ${isActive(n, pathname) ? "active" : ""}`} aria-current={isActive(n, pathname) ? "page" : undefined}>
              <Icon name={n.icon} />
              <span>{t(n.labelKey)}</span>
              {n.to === "/review" && <CountBadge n={reviewCount} label={reviewLabel} />}
            </Link>
          ))}
        </nav>
      </aside>

      <header className="topbar">
        <PropertyButton className="prop-btn" onOpen={() => setSwitcher(true)} />
        <div className="topbar-actions">
          <NavLink to="/review" className="icon-btn" aria-label={reviewCount ? t("app.review_aria", { label: reviewLabel }) : t("app.nav.review")}>
            <Icon name="review" size={22} />
            <CountBadge n={reviewCount} label={reviewLabel} />
          </NavLink>
          <NavLink to="/settings" className="icon-btn" aria-label={t("app.nav.settings")}>
            <Icon name="settings" size={22} />
          </NavLink>
        </div>
      </header>

      <main className="content">
        <IntegrityBanner />
        <AiNoticeBanner />
        <Outlet />
      </main>

      <nav className="tabbar" aria-label={t("app.nav.aria_main")}>
        {[...MAIN_NAV, MORE_TAB].map((n) => {
          const active = isActive(n, pathname);
          return (
            <Link key={n.to} to={n.to} className={`tab-link ${active ? "active" : ""}`} aria-current={active ? "page" : undefined}>
              <span className="tab-icon">
                <Icon name={n.icon} size={22} />
                {n === MORE_TAB && <CountBadge n={reviewCount} label={reviewLabel} />}
              </span>
              <span>{t(n.labelKey)}</span>
            </Link>
          );
        })}
      </nav>

      <PropertySheet open={switcher} onClose={() => setSwitcher(false)} />
    </div>
  );
}
