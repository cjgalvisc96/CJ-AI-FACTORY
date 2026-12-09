import { useState } from "react";
import { api, type Gate, type Me } from "../api";
import { ago, usePolled } from "../hooks";
import { Badge, Card, Empty, Flags, Page, Problem } from "../ui";

const STAGES = ["intake", "spec", "implement", "verify"];
const LINK_LABELS: Record<string, string> = { ticket: "Ticket", pullRequest: "Pull request", infraPullRequest: "Infrastructure PR" };

export function GateDecision({ gate, onDone }: { gate: Gate; onDone: () => void }) {
  const [feedback, setFeedback] = useState("");
  const [target, setTarget] = useState("");
  const [error, setError] = useState<string | null>(null);
  const isRelease = gate.stage === "release";

  const decide = async (decision: string) => {
    try {
      await api.decide(gate.id, { decision, feedback, targetStage: decision === "rework" && target ? target : null });
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className="decision">
      <textarea rows={2} placeholder="Feedback for the agents (required to send back)" value={feedback} onChange={(e) => setFeedback(e.target.value)} />
      <div className="row">
        <button className="primary" onClick={() => void decide("approved")}>
          Approve
        </button>
        {!isRelease && (
          <>
            <button disabled={!feedback} onClick={() => void decide("rework")}>
              Send back to
            </button>
            <select value={target} onChange={(e) => setTarget(e.target.value)}>
              <option value="">this stage</option>
              {STAGES.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </>
        )}
        <button className="danger" onClick={() => void decide("rejected")}>
          Reject
        </button>
      </div>
      <Problem message={error} />
    </div>
  );
}

export function UseCaseDetail({ id }: { id: string; me: Me }) {
  const { data: u, error, refresh } = usePolled(() => api.useCase(id), [id], 3000);
  const [text, setText] = useState("");
  const [kind, setKind] = useState("comment");
  const [target, setTarget] = useState("");
  const [problem, setProblem] = useState<string | null>(null);

  if (!u) return <Page title="Use case"><Problem message={error} />{!error && <Empty>Loading…</Empty>}</Page>;
  const pending = u.gates.filter((g) => g.status === "PENDING");
  const open = !["MONITORING", "REJECTED", "FAILED"].includes(u.status);

  const send = async () => {
    try {
      await api.feedback(u.id, { kind, text, targetStage: kind === "rework" && target ? target : null });
      setText("");
      setProblem(null);
      void refresh();
    } catch (e) {
      setProblem(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <Page title={u.title} subtitle={`${u.id} · ${u.project} · from ${u.source} by ${u.requester}`} action={<a href="#/">← Pipeline</a>}>
      <div className="row">
        <Badge value={u.status} />
        {u.stage && <Badge value={`${u.stage}${u.environment && u.environment !== "factory" ? ` / ${u.environment}` : ""}`} tone="info" />}
        <Flags u={u} />
        <span className="muted">{u.tokensUsed.toLocaleString()} tokens</span>
        {Object.entries(u.links).map(([key, url]) => (
          <a key={key} href={url} target="_blank" rel="noreferrer">
            {LINK_LABELS[key] ?? key.replace(":", " ")} ↗
          </a>
        ))}
      </div>

      {pending.map((gate) => (
        <Card key={gate.id} title={`Approval needed: ${gate.stage} → ${gate.environment}`}>
          <p className="muted">{String(gate.summary.summary ?? "")}</p>
          <GateDecision gate={gate} onDone={() => void refresh()} />
        </Card>
      ))}

      <div className="grid two">
        <div>
          <Card title="Stage runs">
            <table>
              <thead>
                <tr>
                  <th>Stage</th>
                  <th>Env</th>
                  <th>#</th>
                  <th>Status</th>
                  <th>Summary</th>
                </tr>
              </thead>
              <tbody>
                {u.runs.map((r) => (
                  <tr key={`${r.stage}-${r.environment}-${r.attempt}-${r.startedAt}`}>
                    <td>{r.stage}</td>
                    <td>{r.environment}</td>
                    <td>{r.attempt}</td>
                    <td>
                      <Badge value={r.status} />
                      {Boolean(r.output.degraded) && <Badge value="offline model" tone="muted" />}
                    </td>
                    <td>{r.summary}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {u.runs.length === 0 && <Empty>No stage has started yet.</Empty>}
          </Card>
          <Card title="Request">
            <pre className="prose">{u.description || "—"}</pre>
          </Card>
          {open && (
            <Card title="Feedback">
              <textarea rows={3} placeholder="Comment, or tell the factory what to change" value={text} onChange={(e) => setText(e.target.value)} />
              <div className="row">
                <select value={kind} onChange={(e) => setKind(e.target.value)}>
                  <option value="comment">Comment</option>
                  <option value="rework">Interrupt and send back</option>
                  <option value="rejected">Stop this use case</option>
                </select>
                {kind === "rework" && (
                  <select value={target} onChange={(e) => setTarget(e.target.value)}>
                    <option value="">to the current stage</option>
                    {STAGES.map((s) => (
                      <option key={s}>{s}</option>
                    ))}
                  </select>
                )}
                <button className="primary" disabled={!text} onClick={() => void send()}>
                  Send
                </button>
              </div>
              <Problem message={problem} />
            </Card>
          )}
        </div>
        <Card title="Timeline">
          <ol className="timeline">
            {[...u.timeline].reverse().map((e, i) => (
              <li key={i} className={e.kind.split(".")[0]}>
                <div>
                  <b>{e.kind}</b> <span className="muted">{e.actor} · {ago(e.at)}</span>
                </div>
                <p>{e.message}</p>
              </li>
            ))}
          </ol>
        </Card>
      </div>
    </Page>
  );
}
