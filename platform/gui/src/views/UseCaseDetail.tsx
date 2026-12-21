import { useState } from "react";
import { api, type Detail, type Entry, type Gate, type Me, type Run } from "../api";
import { ago, duration, usePolled } from "../hooks";
import { Chip, Empty, Flags, Icon, Problem } from "../ui";

const STAGES = ["intake", "spec", "implement", "verify", "review"];
const LINK_LABELS: Record<string, string> = { ticket: "Ticket", pullRequest: "Pull request", infraPullRequest: "Infrastructure PR" };
const STAGE_HINT: Record<string, string> = {
  intake: "Ticket and triage", spec: "Acceptance criteria", implement: "Sandbox, pull request, CI", verify: "Pre-review, then business approval", review: "A developer reviews and merges",
};
const STATE_LABEL: Record<Station["state"], string> = {
  done: "done", active: "working", waiting: "to decide", failed: "failed", attention: "needs help", idle: "not started",
};

type Station = { key: string; stage: string; environment: string; label: string; hint: string; state: "done" | "active" | "waiting" | "failed" | "attention" | "idle"; runs: Run[]; gate: Gate | null };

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

/** One station per factory stage, one per release environment, and a last one for production monitoring. */
function stations(u: Detail): Station[] {
  const make = (stage: string, environment: string, label: string, hint: string): Station => {
    const runs = u.runs.filter((r) => r.stage === stage && r.environment === environment).sort((a, b) => a.startedAt.localeCompare(b.startedAt));
    const gates = u.gates.filter((g) => g.stage === stage && (stage !== "release" || g.environment === environment));
    const gate = gates.find((g) => g.status === "PENDING") ?? gates[gates.length - 1] ?? null;
    const last = runs[runs.length - 1]?.status;
    const state =
      gate?.status === "PENDING" ? "waiting"
      : last === "RUNNING" ? "active"
      : last === "SUCCEEDED" ? "done"
      : last === "FAILED" ? "failed"
      : last ? "attention"
      : "idle";
    return { key: `${stage}/${environment}`, stage, environment, label, hint, state, runs, gate };
  };
  const live: Station = { key: "live", stage: "live", environment: "", label: "Live", hint: "Monitoring", state: u.status === "MONITORING" ? "done" : "idle", runs: [], gate: null };
  return [...STAGES.map((s) => make(s, "factory", s, STAGE_HINT[s])), ...u.environments.map((e) => make("release", e, e, "Release")), live];
}

const seconds = (r: Run) => (r.endedAt ? (new Date(r.endedAt).getTime() - new Date(r.startedAt).getTime()) / 1000 : null);
const mentions = (e: Entry, s: Station) =>
  s.stage === "live" ? e.kind.startsWith("usecase.") : e.data.stage === s.stage || e.message.toLowerCase().includes(s.stage === "release" ? `release/${s.environment}` : `${s.stage}/`) || e.message.toLowerCase().startsWith(`${s.stage === "release" ? `release started (${s.environment}` : `${s.stage} started`}`);

function Track({ list, selected, onSelect }: { list: Station[]; selected: string; onSelect: (key: string) => void }) {
  const firstRelease = list.findIndex((s) => s.stage === "release");
  return (
    <div className="track" role="tablist" aria-label="Pipeline">
      {list.map((s, index) => (
        <button key={s.key} role="tab" aria-selected={selected === s.key} className={`station ${s.state} ${selected === s.key ? "selected" : ""}`} onClick={() => onSelect(s.key)}>
          <em>{index === 0 ? "factory" : index === firstRelease ? "release" : ""}</em>
          <span className="rail-seg" />
          <b>{s.label}</b>
          <small>{STATE_LABEL[s.state]}</small>
        </button>
      ))}
    </div>
  );
}

function StationPanel({ s, u, onChange }: { s: Station; u: Detail; onChange: () => void }) {
  const entries = u.timeline.filter((e) => mentions(e, s)).reverse();
  return (
    <div className="panel">
      <header>
        <h2>
          {s.stage === "release" ? `Release to ${s.environment}` : s.label[0].toUpperCase() + s.label.slice(1)} <span className="muted">· {s.hint}</span>
        </h2>
        <Chip value={s.state} tone={{ done: "good", active: "info", waiting: "warn", failed: "bad", attention: "warn", idle: "muted" }[s.state]} label={STATE_LABEL[s.state]} />
      </header>

      {s.gate?.status === "PENDING" && (
        <div className="callout">
          <b>A person decides this gate</b>
          <p>{String(s.gate.summary.summary ?? "") || "Policy reserved this step for a human."}</p>
          <GateDecision gate={s.gate} onDone={onChange} />
        </div>
      )}

      {s.state === "active" && (
        <div className="working">
          <i /> Working now · {entries[0]?.message ?? "the agent has the task"}
        </div>
      )}

      {s.runs.length > 0 && (
        <ul className="attempts">
          {[...s.runs].reverse().map((r) => (
            <li key={r.startedAt}>
              <div className="row tight">
                <b>Attempt {r.attempt}</b>
                <Chip value={r.status} />
                {Boolean(r.output.degraded) && <Chip value="offline model" tone="muted" />}
                <small className="muted">
                  {ago(r.startedAt)}
                  {seconds(r) != null && ` · took ${duration(seconds(r))}`}
                </small>
              </div>
              {r.summary && <p>{r.summary}</p>}
            </li>
          ))}
        </ul>
      )}

      {s.gate && s.gate.status !== "PENDING" && (
        <p className="gate-line">
          Gate <Chip value={s.gate.mode} /> <Chip value={s.gate.status} /> {s.gate.decidedBy && <span className="muted">by {s.gate.decidedBy}</span>}
          {s.gate.feedback && <q>{s.gate.feedback}</q>}
        </p>
      )}

      {s.stage === "live" && <p className="muted">{u.status === "MONITORING" ? "Released everywhere it was meant to go. Alerts on this build come back as new requests." : "Reached once the last environment is healthy."}</p>}
      {s.state === "idle" && s.stage !== "live" && <Empty>This step has not started.</Empty>}

      {entries.length > 0 && (
        <details>
          <summary>Activity at this step ({entries.length})</summary>
          <History entries={entries} />
        </details>
      )}
    </div>
  );
}

const History = ({ entries }: { entries: Entry[] }) => (
  <ol className="timeline">
    {entries.map((e, i) => (
      <li key={i} className={e.kind.split(".")[0]}>
        <div>
          <b>{e.kind}</b> <span className="muted">{e.actor} · {ago(e.at)}</span>
        </div>
        <p>{e.message}</p>
      </li>
    ))}
  </ol>
);

export function UseCaseDetail({ id }: { id: string; me: Me }) {
  const { data: u, error, refresh } = usePolled(() => api.useCase(id), [id], 3000);
  const [picked, setPicked] = useState<string | null>(null);
  const [text, setText] = useState("");
  const [kind, setKind] = useState("comment");
  const [target, setTarget] = useState("");
  const [problem, setProblem] = useState<string | null>(null);

  if (!u) return <div className="detail"><Problem message={error} />{!error && <Empty>Loading…</Empty>}</div>;
  const list = stations(u);
  const open = !["MONITORING", "REJECTED", "FAILED"].includes(u.status);
  // Follow the work unless the reader chose a step: the one waiting, else working, else the furthest reached.
  const focus = list.find((s) => s.state === "waiting") ?? list.find((s) => s.state === "active") ?? [...list].reverse().find((s) => s.state !== "idle") ?? list[0];
  const station = list.find((s) => s.key === picked) ?? focus;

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
    <div className="detail">
      <a className="back" href="#/">← All work</a>
      <header className="detail-head">
        <div className="row tight">
          <Chip value={u.status} />
          {u.waitingForApproval && open && <Chip value="needs a decision" tone="warn" />}
          <Flags u={u} />
        </div>
        <h1>{u.title}</h1>
        <p className="meta">
          <code>{u.id}</code> · {u.project} · from {u.source} by <b>{u.requester}</b> · {u.tokensUsed.toLocaleString()} tokens · opened {ago(u.createdAt)}
        </p>
        <div className="row tight">
          {Object.entries(u.links).map(([key, url]) => (
            <a key={key} className="pill" href={url} target="_blank" rel="noreferrer">
              <Icon name="link" size={14} /> {LINK_LABELS[key] ?? key.replace(":", " ")}
            </a>
          ))}
        </div>
      </header>

      <Track list={list} selected={station.key} onSelect={setPicked} />
      <StationPanel s={station} u={u} onChange={() => void refresh()} />

      <div className="grid two">
        <section className="card">
          <header>
            <h2>Request</h2>
          </header>
          <pre className="prose">{u.description || "—"}</pre>
        </section>
        {open && (
          <section className="card">
            <header>
              <h2>Steer it</h2>
            </header>
            <textarea rows={3} placeholder="Comment, or tell the factory what to change" value={text} onChange={(e) => setText(e.target.value)} />
            <div className="row">
              <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Kind of feedback">
                <option value="comment">Comment</option>
                <option value="rework">Interrupt and send back</option>
                <option value="rejected">Stop this request</option>
              </select>
              {kind === "rework" && (
                <select value={target} onChange={(e) => setTarget(e.target.value)} aria-label="Stage to send back to">
                  <option value="">to the current stage</option>
                  {STAGES.map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
              )}
              <button className={kind === "rejected" ? "danger" : "primary"} disabled={!text} onClick={() => void send()}>
                Send
              </button>
            </div>
            <Problem message={problem} />
          </section>
        )}
      </div>

      <details className="card history">
        <summary>Full history · {u.timeline.length} events · last change {ago(u.updatedAt)}</summary>
        <History entries={[...u.timeline].reverse()} />
      </details>
    </div>
  );
}
