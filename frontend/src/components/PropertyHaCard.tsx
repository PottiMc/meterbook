// Which Home Assistant a property uses: the installation-wide connection (add-on or address +
// token), an own instance (e.g. a second house with its own Home Assistant) or none.

import { useState, type FormEvent } from "react";
import { useHaConnection, useHaConnectionMutations, useHaSettings } from "../api/hooks";
import type { PropertyHaConnection, PropertyHaMode } from "../api/types";
import { t, tField } from "../i18n";
import { OptionCards } from "../pages/household/form";
import { Icon } from "./Icon";
import { ErrorBox, Loading, SectionHeader } from "./ui";

const STATUS_TONE: Record<string, string> = { addon: "good", token: "good", own: "good", none: "neutral" };

function StatusPill({ c }: { c: PropertyHaConnection }) {
  const status = (["addon", "token", "own"] as const).find((k) => k === c.effective) ?? "none";
  return (
    <span className={`status-badge tone-${STATUS_TONE[status]}`}>
      <Icon name={status !== "none" ? "checkCircle" : "minusCircle"} size={14} />
      {t(`haconn.status.${status}`)}
    </span>
  );
}

export function PropertyHaCard({ propertyId, name }: { propertyId: number; name: string }) {
  const conn = useHaConnection(propertyId);
  if (conn.isLoading) return <Loading />;
  if (!conn.data) return <ErrorBox error={conn.error} />;
  return <CardBody key={propertyId} propertyId={propertyId} name={name} c={conn.data} />;
}

function CardBody({ propertyId, name, c }: { propertyId: number; name: string; c: PropertyHaConnection }) {
  const settings = useHaSettings();
  const { save, test } = useHaConnectionMutations(propertyId);
  const [mode, setMode] = useState<string>(c.mode);
  const [url, setUrl] = useState(c.url);
  const [token, setToken] = useState("");
  const [saved, setSaved] = useState(false);
  const dirty = mode === "own" && (mode !== c.mode || url.trim() !== c.url || token.trim() !== "");

  const defaultHint =
    c.default_mode === "addon"
      ? t("haconn.default.addon")
      : c.default_mode === "token"
        ? t("haconn.default.token", { url: settings.data?.url ?? "" })
        : t("haconn.default.none");

  const choose = (v: string) => {
    setMode(v);
    setSaved(false);
    test.reset();
    // default and none need nothing more; an own instance is saved with its address and token
    if (v !== "own") save.mutate({ mode: v as PropertyHaMode });
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    test.reset();
    const body: { mode: PropertyHaMode; url: string; token?: string } = { mode: "own", url: url.trim() };
    if (token.trim()) body.token = token.trim();
    save.mutate(body, {
      onSuccess: () => {
        setToken("");
        setSaved(true);
      },
    });
  };

  return (
    <section className="card pad form-section">
      <SectionHeader icon="ha" title={t("haconn.title", { name })} sub={t("haconn.sub")} action={<StatusPill c={c} />} />
      <OptionCards
        legend={t("haconn.legend")}
        hideLegend
        variant="list"
        value={mode}
        onChange={choose}
        choices={[
          { value: "default", label: t("haconn.mode.default"), icon: "home", hint: defaultHint },
          { value: "own", label: t("haconn.mode.own"), icon: "ha", hint: t("haconn.mode.own_hint") },
          { value: "none", label: t("haconn.mode.none"), icon: "minusCircle", hint: t("haconn.mode.none_hint") },
        ]}
      />

      {mode === "own" && (
        <form className="stack ha-own-form" onSubmit={submit}>
          <label className="field">
            <span>{t("haconn.url")}</span>
            <input
              type="url"
              inputMode="url"
              value={url}
              onChange={(e) => (setUrl(e.target.value), setSaved(false))}
              placeholder="http://homeassistant.local:8123"
              autoComplete="off"
              required
            />
          </label>
          <label className="field">
            <span>{t("haconn.token")}</span>
            <input
              type="password"
              value={token}
              onChange={(e) => (setToken(e.target.value), setSaved(false))}
              autoComplete="new-password"
              required={!c.has_token}
            />
            <small className="hint">{c.has_token ? t("haconn.token_saved") : t("haconn.token_hint")}</small>
          </label>
          <div className="form-actions">
            {saved && !dirty && (
              <span className="saved">
                <Icon name="check" size={16} /> {t("haconn.saved")}
              </span>
            )}
            <button type="button" className="btn btn-ghost" onClick={() => test.mutate()} disabled={test.isPending || dirty || c.mode !== "own"}>
              <Icon name="plug" size={18} /> {test.isPending ? t("haconn.testing") : t("haconn.test")}
            </button>
            <button type="submit" className="btn btn-primary" disabled={save.isPending || !dirty}>
              <Icon name="check" size={18} /> {t("haconn.save")}
            </button>
          </div>
          {dirty && c.mode === "own" && <p className="muted small">{t("haconn.save_first")}</p>}
        </form>
      )}

      {test.data &&
        (test.data.ok ? (
          <div className="result result-good">
            <Icon name="checkCircle" size={20} />
            <p>
              <strong>{tField(test.data.message, test.data.message_code, test.data.message_params)}</strong>
              {test.data.location_name ? ` · ${t("common.quoted", { text: test.data.location_name })}` : ""}
            </p>
          </div>
        ) : (
          <div className="result result-bad">
            <Icon name="xCircle" size={20} />
            <p>
              <strong>{t("haconn.no_connection")}</strong> {tField(test.data.message, test.data.message_code, test.data.message_params)}
            </p>
          </div>
        ))}
      <ErrorBox error={save.error ?? test.error} />
    </section>
  );
}
