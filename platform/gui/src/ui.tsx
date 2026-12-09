import type { ReactNode } from "react";

const TONE: Record<string, string> = {
  RECEIVED: "muted", TRIAGING: "info", SPECIFYING: "info", IMPLEMENTING: "info", VERIFYING: "info",
  RELEASING: "info", MONITORING: "good", REJECTED: "bad", FAILED: "bad",
  RUNNING: "info", SUCCEEDED: "good", NEEDS_HUMAN: "warn", INTERRUPTED: "warn",
  PENDING: "warn", APPROVED: "good", REWORK: "warn",
  AUTO: "good", NOTIFY: "info", APPROVAL: "warn", DISABLED: "bad",
  critical: "bad", high: "bad", medium: "warn", low: "muted",
};

export const Badge = ({ value, tone }: { value: string; tone?: string }) => (
  <span className={`badge ${tone ?? TONE[value] ?? "muted"}`}>{value.replace(/_/g, " ").toLowerCase()}</span>
);

export const Card = ({ title, action, children }: { title?: ReactNode; action?: ReactNode; children: ReactNode }) => (
  <section className="card">
    {(title || action) && (
      <header>
        <h2>{title}</h2>
        {action}
      </header>
    )}
    {children}
  </section>
);

export const Page = ({ title, subtitle, action, children }: { title: string; subtitle?: string; action?: ReactNode; children: ReactNode }) => (
  <div className="page">
    <div className="page-head">
      <div>
        <h1>{title}</h1>
        {subtitle && <p className="subtitle">{subtitle}</p>}
      </div>
      {action}
    </div>
    {children}
  </div>
);

export const Empty = ({ children }: { children: ReactNode }) => <p className="empty">{children}</p>;
export const Problem = ({ message }: { message: string | null }) => (message ? <p className="problem">{message}</p> : null);

export const Flags = ({ u }: { u: { infraTouching: boolean; securityTouching: boolean; guardrailTripped: boolean; needsHuman: boolean } }) => (
  <>
    {u.infraTouching && <Badge value="infra" tone="warn" />}
    {u.securityTouching && <Badge value="security" tone="warn" />}
    {u.guardrailTripped && <Badge value="guardrail" tone="bad" />}
    {u.needsHuman && <Badge value="needs human" tone="warn" />}
  </>
);
