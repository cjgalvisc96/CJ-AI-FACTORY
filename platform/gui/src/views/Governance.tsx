import { useState } from "react";
import { api, type Me, type Policy } from "../api";
import { usePolled } from "../hooks";
import { Badge, Card, Page, Problem } from "../ui";

function PolicyEditor({ policy, editable, onSaved }: { policy: Policy; editable: boolean; onSaved: () => void }) {
  const [statement, setStatement] = useState(policy.statement);
  const [message, setMessage] = useState<string | null>(null);
  const dirty = statement !== policy.statement;

  const save = async () => {
    try {
      await api.updatePolicy(policy.id, statement);
      setMessage(null);
      onSaved();
    } catch (e) {
      setMessage(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <details>
      <summary>
        {policy.description || policy.id} {dirty && <Badge value="edited" tone="warn" />}
      </summary>
      <textarea className="code" rows={Math.min(18, statement.split("\n").length + 1)} value={statement} readOnly={!editable} onChange={(e) => setStatement(e.target.value)} spellCheck={false} />
      {editable && (
        <div className="row">
          <button className="primary" disabled={!dirty} onClick={() => void save()}>
            Save policy
          </button>
          <button disabled={!dirty} onClick={() => setStatement(policy.statement)}>
            Revert
          </button>
        </div>
      )}
      <Problem message={message} />
    </details>
  );
}

export function Governance({ me }: { me: Me }) {
  const autonomy = usePolled(api.autonomy, [], 5000);
  const policies = usePolled(api.policies, [], 60000);
  const [problem, setProblem] = useState<string | null>(null);

  const toggle = async () => {
    try {
      await api.killSwitch(!autonomy.data?.killSwitch);
      setProblem(null);
      void autonomy.refresh();
    } catch (e) {
      setProblem(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <Page title="Autonomy & policy" subtitle="Who decides what: evaluated by Amazon Verified Permissions (Cedar) at every gate">
      <Problem message={autonomy.error ?? policies.error ?? problem} />
      <div className="grid two">
        <Card
          title="Effective autonomy matrix"
          action={
            me.admin && (
              <button className={autonomy.data?.killSwitch ? "primary" : "danger"} onClick={() => void toggle()}>
                {autonomy.data?.killSwitch ? "Release kill switch" : "Engage kill switch"}
              </button>
            )
          }
        >
          {autonomy.data?.killSwitch && <p className="problem">The kill switch is engaged: no stage runs autonomously.</p>}
          <table>
            <thead>
              <tr>
                <th>Stage</th>
                <th>Environment</th>
                <th>Mode</th>
              </tr>
            </thead>
            <tbody>
              {autonomy.data?.matrix.map((cell) => (
                <tr key={`${cell.stage}-${cell.environment}`}>
                  <td>{cell.stage}</td>
                  <td>{cell.environment}</td>
                  <td>
                    <Badge value={cell.mode} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="muted">
            Shown for a change with no risk flags. Infrastructure- or security-touching work, an agent asking for help, or a tripped guardrail always
            needs a human.
          </p>
        </Card>
        <Card title="Cedar policies">
          {policies.data?.map((p) => (
            <PolicyEditor key={p.id} policy={p} editable={me.admin} onSaved={() => void Promise.all([policies.refresh(), autonomy.refresh()])} />
          ))}
          {!me.admin && <p className="muted">Only administrators can edit policies.</p>}
        </Card>
      </div>
    </Page>
  );
}
