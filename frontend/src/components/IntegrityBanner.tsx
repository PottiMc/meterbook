import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import { fmtDateTime } from "../lib/format";
import { t } from "../i18n";
import { Icon } from "./Icon";

export const STATUS_KEY = ["system-status"];

export function useSystemStatus() {
  return useQuery({ queryKey: STATUS_KEY, queryFn: api.systemStatus, staleTime: 5 * 60_000 });
}

/**
 * Shown on every page when the database was found damaged at start-up and replaced by a backup
 * (or, without a backup, by an empty one) until it is acknowledged.
 */
export function IntegrityBanner() {
  const { data } = useSystemStatus();
  const qc = useQueryClient();
  const dismiss = useMutation({
    mutationFn: api.dismissIntegrityNotice,
    onSuccess: () => void qc.invalidateQueries({ queryKey: STATUS_KEY }),
  });
  const notice = data?.integrity_notice;
  if (!notice) return null;
  const params = {
    problem: notice.problem ?? "–",
    file: notice.damaged_file ?? "–",
    date: fmtDateTime(notice.backup_created),
  };
  return (
    <div className="alert alert-warn" role="alert">
      <Icon name="warning" size={18} />
      <span>
        <strong>{t("backup.notice.title")}</strong>{" "}
        {notice.code === "restored" ? t("backup.notice.restored", params) : t("backup.notice.no_backup", params)}{" "}
        <Link to="/backup">{t("backup.notice.open")}</Link>
      </span>
      <button type="button" className="btn btn-ghost btn-sm" disabled={dismiss.isPending} onClick={() => dismiss.mutate()}>
        {t("backup.notice.dismiss")}
      </button>
    </div>
  );
}
