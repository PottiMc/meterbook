import { Link } from "react-router-dom";
import { Icon } from "../components/Icon";
import { MORE_NAV, useReviewCount } from "../components/Layout";
import { useCurrentProperty } from "../lib/property";
import { t } from "../i18n";

/** "More" tab: everything that is not used every day. */
export function More() {
  const { current } = useCurrentProperty();
  const reviewCount = useReviewCount();
  return (
    <div className="page narrow">
      <header className="page-head">
        <div>
          <h1>{t("app.nav.more")}</h1>
          {current && <p className="page-sub muted">{current.title}</p>}
        </div>
      </header>
      <ul className="nav-list card">
        {MORE_NAV.map((n) => (
          <li key={n.to}>
            <Link to={n.to} className="nav-row">
              <span className="nav-row-icon">
                <Icon name={n.icon} size={20} />
              </span>
              <span className="nav-row-text">
                <span>{t(n.labelKey)}</span>
                {n.subKey && <span className="muted small">{t(n.subKey)}</span>}
              </span>
              {n.to === "/review" && reviewCount > 0 && <span className="nav-badge is-inline">{reviewCount}</span>}
              <Icon name="chevron" size={18} className="nav-row-chevron" />
            </Link>
          </li>
        ))}
      </ul>
      <p className="muted small center">{t("app.more.footer")}</p>
    </div>
  );
}
