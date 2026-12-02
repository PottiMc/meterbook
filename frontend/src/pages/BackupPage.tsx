import { useRef, useState, type ChangeEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { BackupOut } from "../api/types";
import { Icon } from "../components/Icon";
import { STATUS_KEY } from "../components/IntegrityBanner";
import { Badge, ConfirmButton, ErrorBox, Loading, SectionHeader } from "../components/ui";
import { apiUrl } from "../lib/base";
import { fmtDateTime, fmtNumber } from "../lib/format";
import { t, tx } from "../i18n";

const BACKUPS_KEY = ["backups"];

const KIND_TONE: Record<string, string> = { manual: "info", upload: "accent", restore: "warn" };

const sizeLabel = (bytes: number) => t("backup.size_kb", { n: fmtNumber(bytes / 1024, 0) });

/** After a restore every cached value is stale. */
function useResetAll() {
  const qc = useQueryClient();
  return () => void qc.invalidateQueries();
}

function BackupRow({ b, onRestored }: { b: BackupOut; onRestored: (text: string) => void }) {
  const qc = useQueryClient();
  const resetAll = useResetAll();
  const restore = useMutation({
    mutationFn: () => api.restoreBackup(b.name),
    onSuccess: (r) => {
      resetAll();
      onRestored(t("backup.restored", { date: fmtDateTime(b.created), name: r.previous_state ?? "–" }));
    },
  });
  const remove = useMutation({
    mutationFn: () => api.deleteBackup(b.name),
    onSuccess: () => void qc.invalidateQueries({ queryKey: BACKUPS_KEY }),
  });
  return (
    <li className="card list-row">
      <div className="list-row-main">
        <strong>
          {fmtDateTime(b.created)} <Badge tone={KIND_TONE[b.kind] ?? "neutral"}>{tx(`backup.kind.${b.kind}`, undefined, b.kind)}</Badge>
        </strong>
        <span className="muted small">
          {b.name} · {sizeLabel(b.size)}
        </span>
      </div>
      <div className="list-row-actions">
        <a className="btn btn-ghost btn-sm" href={apiUrl(`/backups/${encodeURIComponent(b.name)}/download`)} download={b.name}
           title={t("backup.download")} aria-label={t("backup.download")}>
          <Icon name="download" size={16} />
        </a>
        <ConfirmButton className="btn btn-ghost btn-sm" confirmLabel={t("backup.restore_confirm")} title={t("backup.restore")}
                       disabled={restore.isPending} onConfirm={() => restore.mutate()}>
          <Icon name="history" size={16} /> {t("backup.restore")}
        </ConfirmButton>
        <ConfirmButton className="btn btn-danger-ghost btn-sm" confirmLabel={t("common.delete")} title={t("backup.delete")}
                       onConfirm={() => remove.mutate()}>
          <Icon name="trash" size={16} />
        </ConfirmButton>
      </div>
      {restore.isPending && <Loading label={t("backup.restoring")} />}
      <ErrorBox error={restore.error ?? remove.error} />
    </li>
  );
}

export function BackupPage() {
  const qc = useQueryClient();
  const { data, isLoading, error } = useQuery({ queryKey: BACKUPS_KEY, queryFn: api.backups });
  const [message, setMessage] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: BACKUPS_KEY });
    void qc.invalidateQueries({ queryKey: STATUS_KEY });
  };
  const create = useMutation({
    mutationFn: api.createBackup,
    onSuccess: (b) => {
      setMessage(t("backup.created", { name: b.name }));
      refresh();
    },
  });
  const upload = useMutation({
    mutationFn: api.uploadBackup,
    onSuccess: (b) => {
      setMessage(t("backup.uploaded", { name: b.name }));
      refresh();
    },
  });
  const onFile = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (file) {
      setMessage(null);
      upload.mutate(file);
    }
  };

  return (
    <div className="page narrow">
      <header className="page-head">
        <div>
          <h1>{t("backup.title")}</h1>
          <p className="muted page-sub">
            <Icon name="history" size={16} /> {t("backup.sub")}
          </p>
        </div>
      </header>

      <section className="card pad">
        <SectionHeader icon="lock" title={t("backup.auto.title")} />
        <p className="muted small">{t("backup.auto.text")}</p>
        {data?.available === false ? (
          <p className="muted small">{t("backup.unavailable")}</p>
        ) : (
          <div className="form-actions">
            <button type="button" className="btn btn-primary" disabled={create.isPending}
                    onClick={() => { setMessage(null); create.mutate(); }}>
              <Icon name="plus" size={18} /> {t("backup.create")}
            </button>
          </div>
        )}
        <ErrorBox error={create.error} />
      </section>

      <section className="card pad">
        <SectionHeader icon="fileJson" title={t("backup.json.title")} />
        <p className="muted small">{t("backup.json.text")}</p>
        <div className="form-actions">
          <a className="btn btn-ghost" href={api.backupJsonUrl()} download>
            <Icon name="download" size={18} /> {t("backup.json.button")}
          </a>
        </div>
      </section>

      {message && (
        <div className="alert alert-info" role="status">
          <Icon name="check" size={18} />
          <span>{message}</span>
        </div>
      )}

      <section className="stack">
        <SectionHeader icon="list" title={t("backup.list.title")} sub={t("backup.restore_hint")} />
        {isLoading && <Loading />}
        <ErrorBox error={error} />
        {data && data.backups.length === 0 && <p className="muted small">{t("backup.list.empty")}</p>}
        {data && data.backups.length > 0 && (
          <ul className="stack">
            {data.backups.map((b) => (
              <BackupRow key={b.name} b={b} onRestored={(text) => { setMessage(text); refresh(); }} />
            ))}
          </ul>
        )}
      </section>

      {data?.available !== false && (
        <section className="card pad">
          <SectionHeader icon="upload" title={t("backup.upload.title")} />
          <p className="muted small">{t("backup.upload.text")}</p>
          <div className="form-actions">
            <button type="button" className="btn btn-ghost" disabled={upload.isPending} onClick={() => inputRef.current?.click()}>
              <Icon name="upload" size={18} /> {t("backup.upload.button")}
            </button>
            <input ref={inputRef} type="file" accept=".sqlite,.db,.sqlite3,.json,application/vnd.sqlite3,application/x-sqlite3,application/json" hidden onChange={onFile} />
          </div>
          {upload.isPending && <Loading />}
          <ErrorBox error={upload.error} />
        </section>
      )}
    </div>
  );
}
