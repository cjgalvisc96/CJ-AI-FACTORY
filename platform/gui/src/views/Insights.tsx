import { api } from "../api";
import { duration, percent, usePolled } from "../hooks";
import { Card, Chip, Empty, Page, Problem } from "../ui";

const Tile = ({ label, value, hint }: { label: string; value: string; hint?: string }) => (
  <div className="tile">
    <small>{label}</small>
    <b>{value}</b>
    {hint && <span>{hint}</span>}
  </div>
);

/** One measure across categories: a single hue, values printed in text ink beside each bar. */
function Bars({ rows, format }: { rows: [string, number][]; format: (n: number) => string }) {
  const max = Math.max(1, ...rows.map(([, value]) => value));
  return (
    <div className="bars">
      {rows.map(([label, value]) => (
        <div key={label} className="bar-row" title={`${label}: ${format(value)}`}>
          <span>{label}</span>
          <div className="bar-track">
            <div className="bar" style={{ width: `${(value / max) * 100}%` }} />
          </div>
          <span className="value">{format(value)}</span>
        </div>
      ))}
    </div>
  );
}

const PHASES: [string, string, string[]][] = [
  ["In flight", "info", ["RECEIVED", "TRIAGING", "SPECIFYING", "IMPLEMENTING", "VERIFYING", "REVIEWING", "RELEASING"]],
  ["Live", "good", ["MONITORING"]],
  ["Stopped", "bad", ["REJECTED", "FAILED"]],
];

/** Where every use case is now. Status colours, each segment named and counted in the legend. */
function Flow({ byStatus }: { byStatus: Record<string, number> }) {
  const parts = PHASES.map(([name, tone, statuses]) => [name, tone, statuses.reduce((n, s) => n + (byStatus[s] ?? 0), 0)] as const);
  const total = parts.reduce((n, [, , count]) => n + count, 0);
  if (!total) return <Empty>No use cases yet.</Empty>;
  return (
    <>
      <div className="flow">
        {parts
          .filter(([, , count]) => count > 0)
          .map(([name, tone, count]) => (
            <div key={name} className={tone} style={{ flexGrow: count }} title={`${name}: ${count} of ${total}`} />
          ))}
      </div>
      <ul className="legend">
        {parts.map(([name, tone, count]) => (
          <li key={name}>
            <i className={tone} />
            {name} <b>{count}</b>
          </li>
        ))}
      </ul>
    </>
  );
}

export function Insights() {
  const { data, error } = usePolled(api.summary, [], 8000);
  if (!data) return <Page title="Insights"><Problem message={error} /></Page>;
  const { kpis, tokens, queues, requests, currency } = data;
  const money = (amount: number | null) => (amount == null ? "no price" : new Intl.NumberFormat(undefined, { style: "currency", currency, maximumFractionDigits: amount < 1 ? 4 : 2 }).format(amount));
  const priced = requests.filter((r) => r.cost != null);
  const spent = priced.reduce((sum, r) => sum + (r.cost ?? 0), 0);
  const byCost = [...requests].sort((a, b) => (b.cost ?? -1) - (a.cost ?? -1));
  const shortModel = (id: string) => id.replace(/^(us|eu|apac|global)\./, "").replace(/^anthropic\./, "").replace(/-v\d+:\d+$/, "");
  const tokensByStage = new Map<string, number>();
  tokens.forEach((t) => tokensByStage.set(t.stage, (tokensByStage.get(t.stage) ?? 0) + t.tokensIn + t.tokensOut));

  return (
    <Page title="Insights" subtitle="Flow, quality and cost of everything the factory has handled">
      <div className="tiles">
        <Tile label="Use cases" value={String(kpis.total)} hint={`${kpis.byStatus.MONITORING ?? 0} live`} />
        <Tile label="Lead time" value={duration(kpis.leadTimeSecondsAvg)} hint="request to last environment" />
        <Tile label="First-pass build" value={percent(kpis.firstPassImplementRate)} hint="green pull request on attempt 1" />
        <Tile label="Rework" value={percent(kpis.reworkRate)} hint="a stage ran more than once" />
        <Tile label="Change failure" value={percent(kpis.changeFailureRate)} hint="releases unhealthy or rolled back" />
        <Tile label="Tokens per use case" value={kpis.tokensPerUseCaseAvg == null ? "–" : Math.round(kpis.tokensPerUseCaseAvg).toLocaleString()} />
        <Tile label="Model cost" value={priced.length ? money(spent) : "–"} hint={priced.length ? `${money(spent / priced.length)} per request` : "no priced model calls yet"} />
        <Tile label="Waiting for a person" value={String(kpis.waitingForApproval)} />
      </div>
      <div className="grid two">
        <Card title="Where work is now">
          <Flow byStatus={kpis.byStatus} />
        </Card>
        <Card title="Average time per stage">
          {Object.keys(kpis.stageSecondsAvg).length ? <Bars rows={Object.entries(kpis.stageSecondsAvg)} format={duration} /> : <Empty>No finished stages yet.</Empty>}
        </Card>
        <Card title="Tokens by stage">
          {tokensByStage.size ? <Bars rows={[...tokensByStage.entries()]} format={(n) => n.toLocaleString()} /> : <Empty>No model calls yet.</Empty>}
        </Card>
        <Card title="Queue depth">
          <Bars rows={Object.entries(queues).map(([name, depth]) => [name.replace("agent-tasks-", ""), depth])} format={String} />
        </Card>
      </div>
      <Card title="Cost and models by request">
        {byCost.length === 0 ? (
          <Empty>No model calls yet.</Empty>
        ) : (
          <table className="costs">
            <thead>
              <tr>
                <th>Request</th>
                <th>State</th>
                <th>Model</th>
                <th className="num">Calls</th>
                <th className="num">Tokens in</th>
                <th className="num">Tokens out</th>
                <th className="num">Cost</th>
              </tr>
            </thead>
            <tbody>
              {byCost.map((r) =>
                r.models.map((m, index) => (
                  <tr key={`${r.useCaseId}-${m.model}`} className={index ? "more" : ""}>
                    {index === 0 && (
                      <>
                        <td rowSpan={r.models.length}>
                          <a href={`#/usecases/${r.useCaseId}`}>{r.title}</a>
                          {r.models.length > 1 && <div className="muted">{money(r.cost)} in total</div>}
                        </td>
                        <td rowSpan={r.models.length}>
                          <Chip value={r.status} />
                        </td>
                      </>
                    )}
                    <td title={m.model}>
                      <code>{shortModel(m.model)}</code>
                    </td>
                    <td className="num">{m.calls}</td>
                    <td className="num">{m.tokensIn.toLocaleString()}</td>
                    <td className="num">{m.tokensOut.toLocaleString()}</td>
                    <td className="num">{money(m.cost)}</td>
                  </tr>
                )),
              )}
            </tbody>
          </table>
        )}
        <p className="muted">Model calls made by the agents, priced from the list configured with the models. The coding sandbox's own model calls are not metered yet, so they are not in these numbers.</p>
      </Card>
    </Page>
  );
}
