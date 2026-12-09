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

function Bars({ rows, format }: { rows: [string, number][]; format: (n: number) => string }) {
  const max = Math.max(1, ...rows.map(([, value]) => value));
  return (
    <div className="bars">
      {rows.map(([label, value]) => (
        <div key={label} className="bar-row">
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

export function Metrics() {
  const { data, error } = usePolled(api.summary, [], 8000);
  if (!data) return <Page title="Metrics"><Problem message={error} /></Page>;
  const { kpis, tokens, queues } = data;
  const tokensByStage = new Map<string, number>();
  tokens.forEach((t) => tokensByStage.set(t.stage, (tokensByStage.get(t.stage) ?? 0) + t.tokensIn + t.tokensOut));

  return (
    <Page title="Metrics" subtitle="Delivery flow, quality and cost">
      <div className="tiles">
        <Tile label="Use cases" value={String(kpis.total)} hint={`${kpis.byStatus.MONITORING ?? 0} delivered`} />
        <Tile label="Lead time" value={duration(kpis.leadTimeSecondsAvg)} hint="request → last environment" />
        <Tile label="First-pass implementation" value={percent(kpis.firstPassImplementRate)} hint="green PR on the first run" />
        <Tile label="Rework rate" value={percent(kpis.reworkRate)} hint="use cases with a repeated stage" />
        <Tile label="Change failure rate" value={percent(kpis.changeFailureRate)} hint="releases rolled back or unhealthy" />
        <Tile label="Tokens per use case" value={kpis.tokensPerUseCaseAvg == null ? "–" : Math.round(kpis.tokensPerUseCaseAvg).toLocaleString()} />
        <Tile label="Waiting for approval" value={String(kpis.waitingForApproval)} />
      </div>
      <div className="grid two">
        <Card title="Average time per stage">
          {Object.keys(kpis.stageSecondsAvg).length ? <Bars rows={Object.entries(kpis.stageSecondsAvg)} format={duration} /> : <Empty>No finished stages yet.</Empty>}
        </Card>
        <Card title="Tokens by stage">
          {tokensByStage.size ? <Bars rows={[...tokensByStage.entries()]} format={(n) => n.toLocaleString()} /> : <Empty>No model calls yet.</Empty>}
        </Card>
        <Card title="Use cases by status">
          <Bars rows={Object.entries(kpis.byStatus)} format={String} />
        </Card>
        <Card title="Queue depth">
          <Bars rows={Object.entries(queues).map(([name, depth]) => [name.replace("agent-tasks-", "agent: "), depth])} format={String} />
        </Card>
      </div>
    </Page>
  );
}
