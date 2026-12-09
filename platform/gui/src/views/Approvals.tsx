import { api } from "../api";
import { ago, usePolled } from "../hooks";
import { Badge, Card, Empty, Page, Problem } from "../ui";
import { GateDecision } from "./UseCaseDetail";

export function Approvals() {
  const { data, error, refresh } = usePolled(api.approvals);
  return (
    <Page title="Approvals" subtitle="Gates the autonomy policy reserved for a human">
      <Problem message={error} />
      {data?.length === 0 && <Empty>Nothing is waiting for you.</Empty>}
      {data?.map((gate) => (
        <Card
          key={gate.id}
          title={
            <>
              <a href={`#/usecases/${gate.useCaseId}`}>{gate.title}</a> <Badge value={`${gate.stage} → ${gate.environment}`} tone="info" />
            </>
          }
          action={<span className="muted">{ago(gate.createdAt)}</span>}
        >
          <p>{String(gate.summary.summary ?? "")}</p>
          <div className="row">
            {Object.entries(gate.context)
              .filter(([, value]) => value === true)
              .map(([key]) => (
                <Badge key={key} value={key.replace(/_/g, " ")} tone="warn" />
              ))}
          </div>
          {gate.canDecide ? <GateDecision gate={gate} onDone={() => void refresh()} /> : <p className="muted">Your groups may not decide this gate.</p>}
        </Card>
      ))}
    </Page>
  );
}
