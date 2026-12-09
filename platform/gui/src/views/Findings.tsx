import { api } from "../api";
import { ago, shortDigest, usePolled } from "../hooks";
import { Badge, Card, Empty, Page, Problem } from "../ui";

export function Findings() {
  const { data, error } = usePolled(api.findings, [], 6000);
  return (
    <Page title="Findings" subtitle="Operational and security signals, triaged and fed back into intake">
      <Problem message={error} />
      <Card>
        <table>
          <thead>
            <tr>
              <th>Severity</th>
              <th>Finding</th>
              <th>Source</th>
              <th>Environment</th>
              <th>Running</th>
              <th>Follow-up</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {data?.map((f) => (
              <tr key={f.id}>
                <td>
                  <Badge value={f.severity} />
                </td>
                <td>
                  <b>{f.title}</b>
                  <div className="muted">{f.category}</div>
                </td>
                <td>{f.source}</td>
                <td>{f.environment}</td>
                <td>{f.correlatedDigest ? <code>{shortDigest(f.correlatedDigest)}</code> : "–"}</td>
                <td>{f.useCaseId ? <a href={`#/usecases/${f.useCaseId}`}>{f.useCaseId}</a> : <span className="muted">not actionable</span>}</td>
                <td className="muted">{ago(f.at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {data?.length === 0 && <Empty>No findings.</Empty>}
      </Card>
    </Page>
  );
}
