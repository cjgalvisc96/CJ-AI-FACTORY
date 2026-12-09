import { api } from "../api";
import { duration, percent, usePolled } from "../hooks";
import { Card, Empty, Page, Problem } from "../ui";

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
  ["In flight", "info", ["RECEIVED", "TRIAGING", "SPECIFYING", "IMPLEMENTING", "VERIFYING", "RELEASING"]],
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
  const { kpis, tokens, queues } = data;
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
    </Page>
  );
}
