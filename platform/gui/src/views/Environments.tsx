import { api } from "../api";
import { ago, shortDigest, usePolled } from "../hooks";
import { Card, Empty, Page, Problem } from "../ui";

export function Environments() {
  const { data, error } = usePolled(api.environments, [], 6000);
  return (
    <Page title="Environments" subtitle="What runs where: one image digest promoted through every environment">
      <Problem message={error} />
      <div className="grid four">
        {data?.map((e) => (
          <Card key={`${e.project}-${e.environment}`} title={e.environment} action={<span className="muted">{e.project}</span>}>
            {e.current ? (
              <>
                <code className="digest">{shortDigest(e.current.digest)}</code>
                <p className="muted">
                  <a href={`#/usecases/${e.current.useCaseId}`}>{e.current.useCaseId}</a> · {ago(e.current.at)}
                </p>
              </>
            ) : (
              <Empty>Nothing released by the factory yet.</Empty>
            )}
            <div className="row">
              <a href={e.healthUrl.replace(/\/healthz$/, "/")} target="_blank" rel="noreferrer">
                Open ↗
              </a>
              {e.consoleUrl && (
                <a href={e.consoleUrl} target="_blank" rel="noreferrer">
                  Argo CD ↗
                </a>
              )}
            </div>
            {e.history.length > 1 && (
              <ul className="history">
                {e.history.slice(1, 6).map((d) => (
                  <li key={d.at}>
                    <code>{shortDigest(d.digest)}</code> <span className="muted">{ago(d.at)}</span>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        ))}
      </div>
    </Page>
  );
}
