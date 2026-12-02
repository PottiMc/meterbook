import { Link } from "react-router-dom";
import { Icon } from "../components/Icon";
import { EmptyState } from "../components/ui";
import { useCurrentProperty } from "../lib/property";
import { ExceptionsSection } from "./property/Exceptions";
import { t } from "../i18n";

/** More → Exception periods */
export function ExceptionsPage() {
  const { current } = useCurrentProperty();
  if (!current) {
    return (
      <EmptyState icon="calendar" title={t("property.none.title")}>
        <p>{t("property.none.text_short")}</p>
        <Link to="/property/new" className="btn btn-primary">
          <Icon name="plus" size={18} /> {t("property.create")}
        </Link>
      </EmptyState>
    );
  }
  return (
    <div className="page narrow">
      <header className="page-head">
        <div>
          <h1>{t("property.exceptions.title")}</h1>
          <p className="page-sub muted">{t("property.exceptions.page_sub")}</p>
        </div>
      </header>
      <ExceptionsSection propertyId={current.id} />
    </div>
  );
}
