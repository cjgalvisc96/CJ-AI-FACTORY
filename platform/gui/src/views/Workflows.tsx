import { Fragment, useState, type FormEvent } from "react";
import { api, type Integration, type Kind, type Me, type Step, type Triggers, type Workflow } from "../api";
import { ago, usePolled } from "../hooks";
import { attempt, Card, Chip, Empty, Icon, Page, Problem } from "../ui";
import { KindMark } from "./Integrations";

type Lookup = { kinds: Map<string, Kind>; integrations: Integration[]; triggers: Triggers };

const actionsOf = (lookup: Lookup, integrationId: string) => lookup.kinds.get(lookup.integrations.find((i) => i.id === integrationId)?.kind ?? "")?.actions ?? [];
const stepFor = (lookup: Lookup, integrationId: string, action?: string): Step => {
  const chosen = actionsOf(lookup, integrationId).find((a) => a.key === action) ?? actionsOf(lookup, integrationId)[0];
  return { integrationId, action: chosen?.key ?? "", params: Object.fromEntries(chosen?.fields.map((f) => [f.key, f.default]) ?? []) };
};

function Editor({ lookup, existing, onClose }: { lookup: Lookup; existing: Workflow | null; onClose: () => void }) {
  const first = lookup.integrations[0]?.id ?? "";
  const [name, setName] = useState(existing?.name ?? "");
  const [trigger, setTrigger] = useState(existing?.trigger ?? "approval.requested");
  const [conditions, setConditions] = useState<Record<string, string>>(existing?.conditions ?? {});
  const [steps, setSteps] = useState<Step[]>(existing?.steps ?? [stepFor(lookup, first)]);
  const [error, setError] = useState<string | null>(null);
  const change = (index: number, step: Step) => setSteps(steps.map((s, n) => (n === index ? step : s)));

  const save = (event: FormEvent) => {
    event.preventDefault();
    void attempt(async () => {
      await api.saveWorkflow(existing?.id ?? null, { name, trigger, conditions, steps, enabled: existing?.enabled ?? true });
      onClose();
    }, setError);
  };

  return (
    <div className="overlay" onClick={onClose}>
      <form className="dialog wide" onSubmit={save} onClick={(e) => e.stopPropagation()}>
        <h2>{existing ? "Edit workflow" : "New workflow"}</h2>
        <label>
          Name
          <input value={name} onChange={(e) => setName(e.target.value)} required maxLength={80} autoFocus placeholder="Tell the team when a decision is needed" />
        </label>
        <div className="fields">
          <label>
            When
            <select value={trigger} onChange={(e) => setTrigger(e.target.value)}>
              {lookup.triggers.triggers.map((t) => (
                <option key={t.key} value={t.key}>
                  {t.label}
                </option>
              ))}
            </select>
          </label>
          {lookup.triggers.conditions.map((key) => (
            <label key={key}>
              Only for {key}
              <input value={conditions[key] ?? ""} onChange={(e) => setConditions({ ...conditions, [key]: e.target.value })} placeholder="any" />
            </label>
          ))}
        </div>
        {steps.map((step, index) => {
          const actions = actionsOf(lookup, step.integrationId);
          return (
            <fieldset key={index}>
              <legend>Then, step {index + 1}</legend>
              <div className="fields">
                <label>
                  On
                  <select value={step.integrationId} onChange={(e) => change(index, stepFor(lookup, e.target.value))}>
                    {lookup.integrations.map((i) => (
                      <option key={i.id} value={i.id}>
                        {i.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Do
                  <select value={step.action} onChange={(e) => change(index, stepFor(lookup, step.integrationId, e.target.value))}>
                    {actions.map((a) => (
                      <option key={a.key} value={a.key}>
                        {a.label}
                      </option>
                    ))}
                  </select>
                </label>
                {steps.length > 1 && (
                  <button type="button" className="ghost" title="Remove this step" onClick={() => setSteps(steps.filter((_, n) => n !== index))}>
                    Remove
                  </button>
                )}
              </div>
              {actions
                .find((a) => a.key === step.action)
                ?.fields.map((f) => (
                  <label key={f.key}>
                    {f.label}
                    {!f.required && " (optional)"}
                    <textarea rows={f.default.includes("\n") ? 3 : 1} value={step.params[f.key] ?? ""} placeholder={f.hint} onChange={(e) => change(index, { ...step, params: { ...step.params, [f.key]: e.target.value } })} />
                  </label>
                ))}
            </fieldset>
          );
        })}
        <div className="row">
          <button type="button" onClick={() => setSteps([...steps, stepFor(lookup, first)])} disabled={steps.length >= 10}>
            <Icon name="plus" size={14} /> Add a step
          </button>
          <small className="muted">
            Use <code>{"{{title}}"}</code> <code>{"{{summary}}"}</code> <code>{"{{stage}}"}</code> <code>{"{{environment}}"}</code> <code>{"{{useCaseId}}"}</code> <code>{"{{url}}"}</code> to insert values from the event; messages and calls also give <code>{"{{sender}}"}</code> <code>{"{{text}}"}</code> <code>{"{{channel}}"}</code> <code>{"{{participants}}"}</code> <code>{"{{recordingUrl}}"}</code>.
          </small>
        </div>
        <Problem message={error} />
        <div className="row end">
          <button type="button" onClick={onClose}>
            Cancel
          </button>
          <button className="primary" type="submit">
            {existing ? "Save" : "Create workflow"}
          </button>
        </div>
      </form>
    </div>
  );
}

function Pipeline({ workflow, lookup }: { workflow: Workflow; lookup: Lookup }) {
  const scope = Object.entries(workflow.conditions)
    .map(([key, value]) => `${key} ${value}`)
    .join(", ");
  return (
    <div className="pipeline">
      <span className="node when">
        <small>When</small>
        <b>{lookup.triggers.triggers.find((t) => t.key === workflow.trigger)?.label ?? workflow.trigger}</b>
        {scope && <small>only for {scope}</small>}
      </span>
      {workflow.steps.map((step, index) => {
        const integration = lookup.integrations.find((i) => i.id === step.integrationId);
        const kind = lookup.kinds.get(integration?.kind ?? "");
        return (
          <Fragment key={index}>
            <Icon name="arrow" size={16} />
            <span className="node">
              <KindMark kind={kind} />
              <span>
                <small>{integration?.name ?? "missing integration"}</small>
                <b>{kind?.actions.find((a) => a.key === step.action)?.label ?? step.action}</b>
              </span>
            </span>
          </Fragment>
        );
      })}
    </div>
  );
}

export function Workflows({ me }: { me: Me }) {
  const catalog = usePolled(api.catalog, [], 600000);
  const triggers = usePolled(api.triggers, [], 600000);
  const integrations = usePolled(api.integrations, [], 15000);
  const workflows = usePolled(api.workflows, [], 5000);
  const deliveries = usePolled(api.deliveries, [], 3000);
  const [editing, setEditing] = useState<Workflow | "new" | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const ready = catalog.data && triggers.data && integrations.data;
  const lookup: Lookup = { kinds: new Map(catalog.data?.map((k) => [k.key, k])), integrations: integrations.data ?? [], triggers: triggers.data ?? { triggers: [], conditions: [] } };
  const act = (action: () => Promise<unknown>) => void attempt(action, setProblem).then(workflows.refresh);
  const canCreate = me.admin && lookup.integrations.length > 0;

  return (
    <Page
      title="Workflows"
      subtitle="What the factory does in other systems when something happens to a request"
      action={
        me.admin && (
          <button className="primary" disabled={!canCreate} title={canCreate ? "" : "Connect an integration first"} onClick={() => setEditing("new")}>
            <Icon name="plus" size={16} /> New workflow
          </button>
        )
      }
    >
      <Problem message={workflows.error ?? integrations.error ?? problem} />
      {ready && workflows.data?.length === 0 && (
        <Empty>
          No workflows yet. {lookup.integrations.length ? "Create one to post a message or open an issue when a request needs a decision, fails or goes live." : <a href="#/integrations">Connect an integration first.</a>}
        </Empty>
      )}
      {ready &&
        workflows.data?.map((w) => (
          <section className={`card workflow ${w.enabled ? "" : "off"}`} key={w.id}>
            <header>
              <h2>{w.name}</h2>
              <Chip value={w.enabled ? "on" : "off"} tone={w.enabled ? "good" : "muted"} />
            </header>
            <Pipeline workflow={w} lookup={lookup} />
            {me.admin && (
              <div className="row">
                <button onClick={() => act(() => api.testWorkflow(w.id))} title="Runs it once with a sample event, against the real systems">
                  Run a test
                </button>
                <button onClick={() => act(() => api.saveWorkflow(w.id, { ...w, enabled: !w.enabled }))}>{w.enabled ? "Turn off" : "Turn on"}</button>
                <button onClick={() => setEditing(w)}>Edit</button>
                <button className="danger" onClick={() => window.confirm(`Delete "${w.name}"?`) && act(() => api.deleteWorkflow(w.id))}>
                  Delete
                </button>
              </div>
            )}
          </section>
        ))}

      <Card title="Recent runs">
        {deliveries.data?.length === 0 && <Empty>Nothing has run yet.</Empty>}
        {!!deliveries.data?.length && (
          <table>
            <thead>
              <tr>
                <th>Result</th>
                <th>Workflow</th>
                <th>Event</th>
                <th>What happened</th>
                <th>When</th>
              </tr>
            </thead>
            <tbody>
              {deliveries.data.map((d) => (
                <tr key={d.id}>
                  <td>
                    <Chip value={d.ok ? "done" : "failed"} tone={d.ok ? "good" : "bad"} />
                  </td>
                  <td>{d.workflowName}</td>
                  <td>
                    {d.eventType}
                    {d.useCaseId ? (
                      <>
                        {" · "}
                        <a href={`#/usecases/${d.useCaseId}`}>request</a>
                      </>
                    ) : (
                      " · test"
                    )}
                  </td>
                  <td>
                    {d.steps.map((s, index) => (
                      <div key={index} className={s.ok ? "" : "bad-text"}>
                        {s.integration}: {s.detail}
                      </div>
                    ))}
                  </td>
                  <td className="muted">{ago(d.at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
      {!me.admin && <p className="muted">Only administrators can create or change workflows.</p>}
      {editing && ready && (
        <Editor
          lookup={lookup}
          existing={editing === "new" ? null : editing}
          onClose={() => {
            setEditing(null);
            void workflows.refresh();
          }}
        />
      )}
    </Page>
  );
}
