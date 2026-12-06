import type { Capability } from "./types";
import { useLanguage } from "./i18n";

interface Props {
  capability?: Capability;
  title: string;
  description: string;
}

export function CapabilityCard({ capability, title, description }: Props) {
  const { t } = useLanguage();
  return (
    <section className="cap-card">
      <div className="cap-head">
        <div>
          <p className="eyebrow">DOMAIN CONTRACT</p>
          <h2>{title}</h2>
          <p className="cap-description">{description}</p>
        </div>
        <span className={capability?.status === "mvp" ? "status-pill mvp" : "status-pill"}>
          {capability?.status === "mvp"
            ? t("capability.mvp")
            : capability
              ? t("capability.skeleton")
              : t("capability.loading")}
        </span>
      </div>
      {capability ? (
        <>
          <p className="cap-maturity">{capability.maturity}</p>
          <div className="cap-columns">
            <div>
              <h3>{t("capability.ready")}</h3>
              <ul>
                {capability.features.map((feature) => (
                  <li key={feature}>{feature}</li>
                ))}
              </ul>
            </div>
            <div>
              <h3>{t("capability.next")}</h3>
              <ul>
                {capability.next_steps.map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ul>
            </div>
          </div>
          <p className="cap-tables">
            {t("capability.contract")}
            {capability.tables.map((table) => (
              <code key={table}>{table}</code>
            ))}
          </p>
        </>
      ) : null}
    </section>
  );
}
