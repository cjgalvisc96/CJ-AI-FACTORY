import { api } from "../api";
import { ago, shortDigest, usePolled } from "../hooks";
import { Card, Empty, Problem } from "../ui";

/** What runs where. Shown in Work under the "Running" filter. */
export function Running() {
  const { data, error } = usePolled(api.environments, [], 6000);
  return (
    <div className="detail">
      <h1>Running now</h1>
      <p className="subtitle">One image digest promoted through every environment. Pick a request on the left to see how it got there.</p>
      <Problem message={error} />
      <div className="grid envs">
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
    </div>
  );
}
