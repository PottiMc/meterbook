import { useState } from "react";
import { currentLang, isAiTranslated, LANG_NAMES, LANGS, setLanguage, t, useLang, type Lang } from "../i18n";
import { Icon } from "./Icon";
import { SectionHeader } from "./ui";

const DISMISS_KEY = "meterbook.aiNoticeDismissed";

function readDismissed(): string | null {
  try {
    return localStorage.getItem(DISMISS_KEY);
  } catch {
    return null;
  }
}

function writeDismissed(lang: string | null): void {
  try {
    if (lang) localStorage.setItem(DISMISS_KEY, lang);
    else localStorage.removeItem(DISMISS_KEY);
  } catch {
    /* storage unavailable */
  }
}

/** Select with the native language names. */
export function LanguagePicker({ id }: { id?: string }) {
  const lang = useLang();
  const [busy, setBusy] = useState(false);
  return (
    <select
      id={id}
      value={lang}
      disabled={busy}
      aria-label={t("lang.label")}
      onChange={(e) => {
        const next = e.target.value as Lang;
        setBusy(true);
        // a new choice shows the AI notice banner again (once)
        writeDismissed(null);
        void setLanguage(next).finally(() => setBusy(false));
      }}
    >
      {LANGS.map((l) => (
        <option key={l} value={l} lang={l}>
          {LANG_NAMES[l]}
        </option>
      ))}
    </select>
  );
}

/** Settings card: picker plus the AI notice for machine-translated languages. */
export function LanguageCard() {
  const lang = useLang();
  return (
    <section className="card pad" id="language">
      <SectionHeader icon="globe" title={t("lang.section_title")} sub={t("lang.section_sub")} />
      <label className="field">
        <span>{t("lang.label")}</span>
        <LanguagePicker />
      </label>
      {isAiTranslated(lang) && (
        <p className="alert alert-info small ai-notice">
          <Icon name="sparkles" size={16} />
          <span>{t("lang.ai_notice")}</span>
        </p>
      )}
    </section>
  );
}

/** One-time banner after switching to an AI-translated language; dismissal is remembered. */
export function AiNoticeBanner() {
  const lang = useLang();
  const [dismissed, setDismissed] = useState(readDismissed);
  if (!isAiTranslated(lang) || dismissed === lang) return null;
  return (
    <div className="alert alert-info ai-banner" role="note">
      <Icon name="sparkles" size={18} />
      <span>{t("lang.ai_notice")}</span>
      <button
        type="button"
        className="icon-btn icon-btn-sm ai-banner-close"
        aria-label={t("lang.dismiss")}
        onClick={() => {
          writeDismissed(currentLang());
          setDismissed(currentLang());
        }}
      >
        <Icon name="close" size={16} />
      </button>
    </div>
  );
}
