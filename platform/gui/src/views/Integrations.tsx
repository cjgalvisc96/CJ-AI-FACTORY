import { useState, type FormEvent } from "react";
import { api, type Integration, type Kind, type Me } from "../api";
import { ago, usePolled } from "../hooks";
import { attempt, Chip, Empty, Icon, Page, Problem } from "../ui";

/** A neutral monogram: the factory ships no third-party logos. */
export const KindMark = ({ kind }: { kind: Kind | undefined }) => <span className="kind-mark">{(kind?.label ?? "?").replace(/[^A-Z]/g, "").slice(0, 2) || kind?.label.slice(0, 2)}</span>;

const health = (i: Integration): [string, string] => {
  if (!i.enabled) return ["off", "muted"];
  if (i.lastStatus === "testing") return ["testing", "info"];
  if (i.lastStatus.startsWith("ok")) return ["working", "good"];
  if (i.lastStatus.startsWith("failed")) return ["failing", "bad"];
  return ["not tested", "muted"];
};

function Editor({ kind, existing, onClose }: { kind: Kind; existing: Integration | null; onClose: () => void }) {
  const [name, setName] = useState(existing?.name ?? kind.label);
  const [enabled, setEnabled] = useState(existing?.enabled ?? true);
  const [values, setValues] = useState<Record<string, string>>(existing?.settings ?? Object.fromEntries(kind.settings.map((f) => [f.key, f.default])));
  const [error, setError] = useState<string | null>(null);

  const save = (event: FormEvent) => {
    event.preventDefault();
    void attempt(async () => {
      await api.saveIntegration(existing?.id ?? null, { kind: kind.key, name, settings: values, enabled });
      onClose();
    }, setError);
  };

  return (
    <div className="overlay" onClick={onClose}>
      <form className="dialog" onSubmit={save} onClick={(e) => e.stopPropagation()}>
        <h2>
          {existing ? "Edit" : "Connect"} {kind.label}
        </h2>
        <p className="muted">{kind.description}</p>
        <label>
          Name
          <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={80} autoFocus />
        </label>
        {kind.settings.map((f) => (
          <label key={f.key}>
            {f.label}
            {!f.required && " (optional)"}
            <input
              type={f.secret ? "password" : "text"}
              autoComplete="off"
              value={values[f.key] ?? ""}
              required={f.required && !(f.secret && existing)}
              placeholder={f.secret && existing ? "Stored. Leave empty to keep it." : f.hint}
              onChange={(e) => setValues({ ...values, [f.key]: e.target.value })}
            />
          </label>
        ))}
        {kind.settings.some((f) => f.secret) && <p className="muted">Credentials are stored in the secrets vault. They cannot be read back here, only replaced.</p>}
        <label className="switch">
          <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} /> Enabled
        </label>
        <Problem message={error} />
        <div className="row end">
          <button type="button" onClick={onClose}>
            Cancel
          </button>
          <button className="primary" type="submit">
            {existing ? "Save" : "Connect"}
          </button>
        </div>
      </form>
    </div>
  );
}

export function Integrations({ me }: { me: Me }) {
  const catalog = usePolled(api.catalog, [], 600000);
  const connected = usePolled(api.integrations, [], 3000);
  const [editing, setEditing] = useState<{ kind: Kind; existing: Integration | null } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const kinds = new Map(catalog.data?.map((k) => [k.key, k]));
  const act = (action: () => Promise<unknown>) => void attempt(action, setProblem).then(connected.refresh);

  return (
    <Page title="Integrations" subtitle="The systems requests come in from, and the ones the factory writes back to">
      <Problem message={catalog.error ?? connected.error ?? problem} />
      <h2 className="section">Connected</h2>
      {connected.data?.length === 0 && <Empty>Nothing connected yet. Pick a system below.</Empty>}
      <div className="grid cards">
        {connected.data?.map((i) => {
          const kind = kinds.get(i.kind);
          const [word, tone] = health(i);
          return (
            <section className="card connection" key={i.id}>
              <header>
                <KindMark kind={kind} />
                <div>
                  <h2>{i.name}</h2>
                  <small className="muted">{kind?.label ?? i.kind}</small>
                </div>
                <Chip value={word} tone={tone} />
              </header>
              <dl>
                {Object.entries(i.settings).map(([key, value]) => (
                  <div key={key}>
                    <dt>{kind?.settings.find((f) => f.key === key)?.label ?? key}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
                {kind?.inboundUrl &&
                  [
                    ["Messages that start a request", kind.inboundUrl],
                    ["Messages to monitor", kind.monitorUrl],
                    ["Call transcripts", kind.recordingsUrl],
                  ].map(([label, url]) => (
                    <div key={label}>
                      <dt>{label}</dt>
                      <dd>
                        <code>{url}</code>
                      </dd>
                    </div>
                  ))}
              </dl>
              {i.lastCheckedAt && i.lastStatus !== "testing" && (
                <p className={i.lastStatus.startsWith("failed") ? "problem" : "muted"}>
                  {i.lastStatus} · {ago(i.lastCheckedAt)}
                </p>
              )}
              {me.admin && (
                <div className="row">
                  <button onClick={() => act(() => api.testIntegration(i.id))} disabled={!i.enabled || i.lastStatus === "testing"} title="Runs its first action once, with sample content, against the real system">
                    Send a test
                  </button>
                  <button onClick={() => kind && setEditing({ kind, existing: i })}>Edit</button>
                  <button className="danger" onClick={() => window.confirm(`Disconnect ${i.name}?`) && act(() => api.deleteIntegration(i.id))}>
                    Disconnect
                  </button>
                </div>
              )}
            </section>
          );
        })}
      </div>

      <h2 className="section">Available</h2>
      <div className="grid cards">
        {catalog.data?.map((kind) => (
          <button key={kind.key} className="kind" disabled={!me.admin} onClick={() => setEditing({ kind, existing: null })}>
            <KindMark kind={kind} />
            <span>
              <b>{kind.label}</b>
              <small>{kind.description}</small>
              <span className="row tight">
                {kind.inboundUrl && <Chip value="messages and calls in" tone="info" />}
                {kind.actions.map((a) => (
                  <Chip key={a.key} value={a.label.toLowerCase()} />
                ))}
              </span>
            </span>
            {me.admin && <Icon name="plus" size={16} />}
          </button>
        ))}
      </div>
      {!me.admin && <p className="muted">Only administrators can connect or change integrations.</p>}
      {editing && (
        <Editor
          {...editing}
          onClose={() => {
            setEditing(null);
            void connected.refresh();
          }}
        />
      )}
    </Page>
  );
}
