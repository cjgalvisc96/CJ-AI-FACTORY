import { useState, type FormEvent } from "react";
import { api, type UseCase } from "../api";
import { ago, usePolled } from "../hooks";
import { Badge, Flags, Page, Problem } from "../ui";

const COLUMNS: [string, string[]][] = [
  ["Intake", ["RECEIVED", "TRIAGING"]],
  ["Spec", ["SPECIFYING"]],
  ["Implement", ["IMPLEMENTING"]],
  ["Verify", ["VERIFYING"]],
  ["Release", ["RELEASING"]],
  ["Monitoring", ["MONITORING"]],
  ["Stopped", ["REJECTED", "FAILED"]],
];

function Ticket({ u }: { u: UseCase }) {
  return (
    <a className={`ticket ${u.waitingForApproval ? "waiting" : ""}`} href={`#/usecases/${u.id}`}>
      <b>{u.title}</b>
      <div className="row">
        {u.waitingForApproval && <Badge value="awaiting approval" tone="warn" />}
        {u.status === "RELEASING" && u.environment && !u.waitingForApproval && <Badge value={u.environment} tone="info" />}
        {(u.status === "REJECTED" || u.status === "FAILED") && <Badge value={u.status} />}
        <Flags u={u} />
      </div>
      <small>
        {u.source} · {u.requester} · {ago(u.updatedAt)}
      </small>
    </a>
  );
}

function NewUseCase({ onClose }: { onClose: () => void }) {
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    try {
      await api.submit({ title, description });
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className="overlay" onClick={onClose}>
      <form className="card dialog" onSubmit={submit} onClick={(e) => e.stopPropagation()}>
        <h2>New use case</h2>
        <label>
          Title
          <input value={title} onChange={(e) => setTitle(e.target.value)} autoFocus required maxLength={200} />
        </label>
        <label>
          What is needed, and how will we know it works?
          <textarea rows={7} value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        <Problem message={error} />
        <div className="row end">
          <button type="button" onClick={onClose}>
            Cancel
          </button>
          <button className="primary" type="submit">
            Submit to the factory
          </button>
        </div>
      </form>
    </div>
  );
}

export function Board() {
  const { data, error, refresh } = usePolled(api.useCases);
  const [creating, setCreating] = useState(false);
  const useCases = data ?? [];

  return (
    <Page
      title="Pipeline"
      subtitle="Every use case, from request to production"
      action={
        <button className="primary" onClick={() => setCreating(true)}>
          New use case
        </button>
      }
    >
      <Problem message={error} />
      <div className="board">
        {COLUMNS.map(([name, statuses]) => {
          const items = useCases.filter((u) => statuses.includes(u.status));
          return (
            <div className="column" key={name}>
              <h3>
                {name} <span>{items.length}</span>
              </h3>
              {items.map((u) => (
                <Ticket key={u.id} u={u} />
              ))}
            </div>
          );
        })}
      </div>
      {creating && (
        <NewUseCase
          onClose={() => {
            setCreating(false);
            setTimeout(() => void refresh(), 1500);
          }}
        />
      )}
    </Page>
  );
}
