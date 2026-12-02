// Setup assistant (/setup): asks the most important things on the first start and can be
// opened again from the settings. Every step saves on "Next", so leaving halfway loses nothing.

import { useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useOnboarding, useOnboardingMutation } from "../../api/hooks";
import type { OnboardingOut } from "../../api/types";
import { Icon } from "../../components/Icon";
import { Loading } from "../../components/ui";
import { assetUrl } from "../../lib/base";
import { useCurrentProperty } from "../../lib/property";
import { HeatingStep, HouseholdStep, PropertyStep, StartStep } from "./basics";
import { BillsStep } from "./bills";
import { DoneStep, HaStep, LocationStep, MetersStep } from "./connect";
import { isQuestionStep, STEPS, stepTitle, type StepId } from "./frame";
import { t } from "../../i18n";

export function SetupWizard() {
  const { isLoading } = useCurrentProperty();
  const onboarding = useOnboarding();
  if (isLoading || onboarding.isLoading) {
    return (
      <div className="wiz-shell">
        <Loading />
      </div>
    );
  }
  // an older backend without the onboarding route: the assistant still works, it just isn't remembered
  return <Wizard state={onboarding.data} />;
}

function Wizard({ state }: { state: OnboardingOut | undefined }) {
  const { current, properties, select } = useCurrentProperty();
  const mark = useOnboardingMutation();
  const navigate = useNavigate();
  const location = useLocation();
  const firstRun = properties.length === 0;
  const resume = state?.state === "started" && isQuestionStep(state.step) && current !== undefined;

  const [step, setStep] = useState<StepId>(resume ? (state!.step as StepId) : "start");
  const [target, setTarget] = useState<"current" | "new">("current");
  const [propertyId, setPropertyId] = useState<number | null>(current?.id ?? null);
  const property = properties.find((p) => p.id === propertyId);
  // a finished run that is opened again stays "done"; anything else remembers how far it got
  const record = state?.state !== "done";

  const go = (next: StepId) => {
    setStep(next);
    window.scrollTo({ top: 0 });
    if (record && isQuestionStep(next) && next !== "property") mark.mutate({ state: "started", step: next });
  };

  useEffect(() => {
    if (step === "done" && state?.state !== "done") mark.mutate({ state: "done" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step]);

  const from = (location.state as { from?: string } | null)?.from ?? "/";
  const close = () => {
    if (!state || state.state === "open") mark.mutate({ state: "skipped" });
    navigate(from, { replace: true });
  };

  const index = STEPS.findIndex((s) => s.id === step);
  const order: StepId[] = ["start", ...STEPS.map((s) => s.id), "done"];
  const nextOf = (s: StepId) => order[order.indexOf(s) + 1] ?? "done";
  const backOf = (s: StepId) => order[Math.max(0, order.indexOf(s) - 1)] ?? "start";
  const props = { propertyId, next: () => go(nextOf(step)), back: () => go(backOf(step)) };

  return (
    <div className="wiz-shell">
      <header className="wiz-top">
        <Link to="/" className="logo" onClick={(e) => (e.preventDefault(), close())}>
          <img src={assetUrl("icon.svg")} alt="" width={28} height={28} />
          <span>Meterbook</span>
        </Link>
        {step !== "done" && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={close}>
            {step === "start" && firstRun ? t("setup.later") : t("setup.close")} <Icon name="close" size={16} />
          </button>
        )}
      </header>

      {index >= 0 && (
        <nav className="wiz-progress" aria-label={t("setup.progress_aria")}>
          <p className="muted small">
            {t("setup.progress", { n: index + 1, total: STEPS.length })} · <strong>{stepTitle(STEPS[index]!.id)}</strong>
          </p>
          <ol>
            {STEPS.map((s, i) => (
              <li key={s.id} className={i < index ? "is-done" : i === index ? "is-current" : undefined}>
                <button
                  type="button"
                  onClick={() => go(s.id)}
                  // jumping ahead only makes sense once there is a property to fill in
                  disabled={propertyId === null || i === index}
                  aria-current={i === index ? "step" : undefined}
                  aria-label={`${i + 1}. ${stepTitle(s.id)}`}
                  title={stepTitle(s.id)}
                />
              </li>
            ))}
          </ol>
        </nav>
      )}

      <main className="wiz-main">
        {step === "start" && (
          <StartStep
            firstRun={firstRun}
            current={current}
            target={target}
            onTarget={(choice) => {
              setTarget(choice);
              setPropertyId(choice === "new" ? null : (current?.id ?? null));
            }}
            onStart={() => go("property")}
            onLater={close}
          />
        )}
        {step === "property" && (
          <PropertyStep
            // keyed by the choice, not the id: creating the property must not remount the step mid-save
            key={target}
            {...props}
            property={property}
            onCreated={(p) => {
              select(p.id);
              setPropertyId(p.id);
            }}
          />
        )}
        {step === "heating" && <HeatingStep {...props} />}
        {step === "household" && <HouseholdStep {...props} />}
        {step === "meters" && <MetersStep {...props} />}
        {step === "bills" && <BillsStep {...props} />}
        {step === "ha" && <HaStep {...props} />}
        {step === "location" && <LocationStep {...props} />}
        {step === "done" && <DoneStep property={property} onEdit={go} />}
      </main>
    </div>
  );
}
