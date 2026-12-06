import type { Capability } from "./types";

interface Props {
  capability?: Capability;
  title: string;
  description: string;
}

export function CapabilityCard({ capability, title, description }: Props) {
  return (
    <section className="cap-card">
      <div className="cap-head">
        <div>
          <p className="eyebrow">DOMAIN CONTRACT</p>
          <h2>{title}</h2>
          <p className="cap-description">{description}</p>
        </div>
        <span className={capability?.status === "mvp" ? "status-pill mvp" : "status-pill"}>
          {capability?.status === "mvp" ? "MVP 可用" : capability ? "阶段 2 骨架" : "加载中"}
        </span>
      </div>
      {capability ? (
        <>
          <p className="cap-maturity">{capability.maturity}</p>
          <div className="cap-columns">
            <div>
              <h3>已就绪</h3>
              <ul>
                {capability.features.map((feature) => (
                  <li key={feature}>{feature}</li>
                ))}
              </ul>
            </div>
            <div>
              <h3>下一步</h3>
              <ul>
                {capability.next_steps.map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ul>
            </div>
          </div>
          <p className="cap-tables">
            数据契约：{capability.tables.map((table) => <code key={table}>{table}</code>)}
          </p>
        </>
      ) : null}
    </section>
  );
}
