import { useMemo, useState, type FormEvent } from "react";
import { api, type Me, type UseCase } from "../api";
import { ago, usePolled } from "../hooks";
import { Chip, Empty, Flags, Icon, Problem } from "../ui";
import { Running } from "./Environments";
import { UseCaseDetail } from "./UseCaseDetail";

const ORDER = ["RECEIVED", "TRIAGING", "SPECIFYING", "IMPLEMENTING", "VERIFYING", "REVIEWING", "RELEASING", "MONITORING"];
const STOPPED = ["REJECTED", "FAILED"];
const needsPerson = (u: UseCase) => u.waitingForApproval || u.needsHuman;

const FILTERS: [string, string, (u: UseCase) => boolean][] = [
  ["all", "All", () => true],
  ["decide", "Needs a decision", (u) => needsPerson(u) && !STOPPED.includes(u.status)],
  ["flight", "In flight", (u) => !needsPerson(u) && !STOPPED.includes(u.status) && u.status !== "MONITORING"],
  ["live", "Running", (u) => u.status === "MONITORING"],
  ["stopped", "Stopped", (u) => STOPPED.includes(u.status)],
];

const EXAMPLES = [
  ["Show the build version in the footer", "Operators want to see which build is running.\n- The home page footer shows the version\n- The health endpoint keeps reporting it"],
  ["Add a /ready endpoint", "The platform needs a readiness probe separate from liveness.\n- GET /ready answers 200 once the app can serve\n- Covered by a test"],
  ["Greet returning visitors", "The home page says \"Welcome back\" on a second visit.\n- No personal data is stored\n- Works without JavaScript"],
];

/** How far a use case has travelled, as six segments. Position, not colour, carries the meaning. */
function Progress({ u }: { u: UseCase }) {
  const steps = STOPPED.includes(u.status) ? 0 : Math.max(0, ORDER.indexOf(u.status));
  return (
    <span className={`progress ${STOPPED.includes(u.status) ? "halted" : ""}`} aria-hidden="true">
      {[1, 2, 3, 4, 5, 6].map((n) => (
        <i key={n} className={n <= steps ? "on" : ""} />
      ))}
    </span>
  );
}

function Item({ u, active }: { u: UseCase; active: boolean }) {
  return (
    <a className={`item ${active ? "active" : ""} ${needsPerson(u) && !STOPPED.includes(u.status) ? "waiting" : ""}`} href={`#/usecases/${u.id}`}>
      <div className="item-top">
        {needsPerson(u) && !STOPPED.includes(u.status) ? <Chip value="needs a decision" tone="warn" /> : <Chip value={u.status} />}
        <small>{ago(u.updatedAt)}</small>
      </div>
      <b>{u.title}</b>
      <div className="item-foot">
        <small>{u.requester}</small>
        <Progress u={u} />
      </div>
      {(u.infraTouching || u.securityTouching || u.guardrailTripped) && (
        <div className="row tight">
          <Flags u={{ ...u, needsHuman: false }} />
        </div>
      )}
    </a>
  );
}

function NewRequest({ onClose }: { onClose: (id?: string) => void }) {
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    try {
      onClose((await api.submit({ title, description })).id);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className="overlay" onClick={() => onClose()}>
      <form className="dialog" onSubmit={submit} onClick={(e) => e.stopPropagation()}>
        <h2>New request</h2>
        <p className="muted">Say what you need and how we will know it works. The factory files a ticket, writes a spec, builds it in a sandbox and releases it through the gates policy sets.</p>
        <label>
          Title
          <input value={title} onChange={(e) => setTitle(e.target.value)} autoFocus required maxLength={200} placeholder="A short name for the change" />
        </label>
        <label>
          Details and acceptance criteria
          <textarea rows={6} value={description} onChange={(e) => setDescription(e.target.value)} placeholder="Who needs it, what should happen, what must not change" />
        </label>
        <div className="examples">
          <small>Start from an example</small>
          {EXAMPLES.map(([name, text]) => (
            <button
              type="button"
              key={name}
              className="pill"
              onClick={() => {
                setTitle(name);
                setDescription(text);
              }}
            >
              {name}
            </button>
          ))}
        </div>
        <Problem message={error} />
        <div className="row end">
          <button type="button" onClick={() => onClose()}>
            Cancel
          </button>
          <button className="primary" type="submit">
            Send to the factory
          </button>
        </div>
      </form>
    </div>
  );
}

export function Work({ me, selected, preset }: { me: Me; selected: string | null; preset?: string }) {
  const { data, error, refresh } = usePolled(api.useCases);
  const [filter, setFilter] = useState(preset ?? "all");
  const [query, setQuery] = useState("");
  const [mine, setMine] = useState(false);
  const [creating, setCreating] = useState(false);

  const all = useMemo(() => [...(data ?? [])].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt)), [data]);
  const scoped = all.filter((u) => (!mine || u.requester === me.id) && `${u.title} ${u.id} ${u.requester}`.toLowerCase().includes(query.toLowerCase()));
  const test = FILTERS.find(([key]) => key === filter)![2];
  const shown = scoped.filter(test);
  // "Running" answers "what is live where" first; a request opens when one is picked.
  const overview = filter === "live" && !selected;
  const current = overview ? null : (selected ?? shown[0]?.id ?? null);

  return (
    <div className={`work ${selected ? "has-selection" : ""}`}>
      <section className="worklist">
        <header>
          <div>
            <h1>Work</h1>
            <p className="subtitle">From idea to production</p>
          </div>
          <button className="primary" onClick={() => setCreating(true)}>
            <Icon name="plus" size={16} /> New request
          </button>
        </header>
        <div className="search">
          <Icon name="search" size={16} />
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search title, id or requester" aria-label="Search" />
          <label className="switch" title="Only requests you submitted">
            <input type="checkbox" checked={mine} onChange={(e) => setMine(e.target.checked)} /> Mine
          </label>
        </div>
        <div className="filters" role="tablist">
          {FILTERS.map(([key, label, match]) => (
            <button
              key={key}
              role="tab"
              aria-selected={filter === key}
              className={filter === key ? "on" : ""}
              onClick={() => {
                setFilter(key);
                if (selected) window.location.hash = "/";
              }}
            >
              {label} <b>{scoped.filter(match).length}</b>
            </button>
          ))}
        </div>
        <Problem message={error} />
        <div className="items">
          {shown.map((u) => (
            <Item key={u.id} u={u} active={u.id === current} />
          ))}
          {data && shown.length === 0 && <Empty>{all.length ? "Nothing matches these filters." : "No requests yet. Create the first one."}</Empty>}
        </div>
      </section>
      <section className="workdetail">
        {overview ? <Running /> : current ? <UseCaseDetail key={current} id={current} me={me} /> : <Empty>Select a request to see its pipeline.</Empty>}
      </section>
      {creating && (
        <NewRequest
          onClose={(id) => {
            setCreating(false);
            setTimeout(() => void refresh(), 1500);
            if (id) window.location.hash = `/usecases/${id}`;
          }}
        />
      )}
    </div>
  );
}
