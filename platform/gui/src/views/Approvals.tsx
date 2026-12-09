import { api } from "../api";
import { ago, usePolled } from "../hooks";
import { Chip, Card, Empty, Page, Problem } from "../ui";
import { GateDecision } from "./UseCaseDetail";

export function Approvals() {
  const { data, error, refresh } = usePolled(api.approvals);
  return (
    <Page title="Decide" subtitle="Gates that policy reserved for a person">
      <Problem message={error} />
      {data?.length === 0 && <Empty>Nothing is waiting for you.</Empty>}
      {data?.map((gate) => (
        <Card
          key={gate.id}
          title={
            <>
              <a href={`#/usecases/${gate.useCaseId}`}>{gate.title}</a> <Chip value={`${gate.stage} → ${gate.environment}`} tone="info" />
            </>
          }
          action={<span className="muted">{ago(gate.createdAt)}</span>}
        >
          <p>{String(gate.summary.summary ?? "")}</p>
          <div className="row">
            {Object.entries(gate.context)
              .filter(([, value]) => value === true)
              .map(([key]) => (
                <Chip key={key} value={key.replace(/([A-Z])/g, " $1").toLowerCase()} tone="warn" />
              ))}
          </div>
          {gate.canDecide ? <GateDecision gate={gate} onDone={() => void refresh()} /> : <p className="muted">Your groups may not decide this gate.</p>}
        </Card>
      ))}
    </Page>
  );
}
