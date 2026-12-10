import { useRef, useState, type ChangeEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { t } from "../i18n";
import { Icon } from "./Icon";
import { ErrorBox, Loading } from "./ui";

/**
 * Take over everything from a Meterbook backup (JSON export or .sqlite) in one go: upload, restore,
 * on to the overview. For moving to another installation, e.g. from the stable to the beta add-on.
 *
 * ``replaces``: this installation already has data; asks before replacing it (the current state is
 * backed up by the restore anyway).
 */
export function RestoreFromFile({ replaces, className = "btn btn-ghost" }: { replaces: boolean; className?: string }) {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const run = useMutation({
    mutationFn: async (f: File) => {
      const uploaded = await api.uploadBackup(f);
      return api.restoreBackup(uploaded.name);
    },
    onSuccess: async () => {
      setFile(null);
      // every cached value belongs to the replaced data
      await qc.invalidateQueries();
      navigate("/", { replace: true });
    },
  });
  const onFile = (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    run.reset();
    if (replaces) setFile(f);
    else run.mutate(f);
  };
  return (
    <div className="restore-file">
      {file && !run.isPending ? (
        <div className="alert alert-warn" role="alert">
          <Icon name="history" size={18} />
          <span>
            {t("backup.restore_file.confirm", { name: file.name })}
            <span className="form-actions">
              <button type="button" className="btn btn-danger btn-sm" onClick={() => run.mutate(file)}>
                {t("backup.restore_confirm")}
              </button>
              <button type="button" className="btn btn-ghost btn-sm" onClick={() => setFile(null)}>
                {t("common.cancel")}
              </button>
            </span>
          </span>
        </div>
      ) : (
        <button type="button" className={className} disabled={run.isPending} onClick={() => input.current?.click()}>
          <Icon name="history" size={18} /> {t("backup.restore_file.button")}
        </button>
      )}
      <input
        ref={input}
        type="file"
        accept=".json,.sqlite,.db,.sqlite3,application/json,application/vnd.sqlite3,application/x-sqlite3"
        hidden
        onChange={onFile}
      />
      {run.isPending && <Loading label={t("backup.restoring")} />}
      <ErrorBox error={run.error} />
    </div>
  );
}
