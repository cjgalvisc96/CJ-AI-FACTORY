import type { ReactNode } from "react";

const TONE: Record<string, string> = {
  RECEIVED: "muted", TRIAGING: "info", SPECIFYING: "info", IMPLEMENTING: "info", VERIFYING: "info", REVIEWING: "info",
  RELEASING: "info", MONITORING: "good", REJECTED: "bad", FAILED: "bad",
  RUNNING: "info", SUCCEEDED: "good", NEEDS_HUMAN: "warn", INTERRUPTED: "warn",
  PENDING: "warn", APPROVED: "good", REWORK: "warn",
  AUTO: "good", NOTIFY: "info", APPROVAL: "warn", DISABLED: "bad",
  critical: "bad", high: "bad", medium: "warn", low: "muted",
};
const LABEL: Record<string, string> = {
  RECEIVED: "received", TRIAGING: "intake", SPECIFYING: "spec", IMPLEMENTING: "building", VERIFYING: "verifying", REVIEWING: "tech review",
  RELEASING: "releasing", MONITORING: "live", REJECTED: "stopped", FAILED: "failed",
};

/** A status is never colour alone: the chip carries a shape-coded dot and the word. */
export const Chip = ({ value, tone, label }: { value: string; tone?: string; label?: string }) => (
  <span className={`chip ${tone ?? TONE[value] ?? "muted"}`}>
    <i />
    {label ?? LABEL[value] ?? value.replace(/_/g, " ").toLowerCase()}
  </span>
);

export const Card = ({ title, action, children, className }: { title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string }) => (
  <section className={`card ${className ?? ""}`}>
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

/** Runs an action that can fail and keeps the failure where the person is looking. */
export const attempt = async (action: () => Promise<unknown>, report: (message: string | null) => void) => {
  try {
    await action();
    report(null);
  } catch (e) {
    report(e instanceof Error ? e.message : String(e));
  }
};

export const Empty = ({ children }: { children: ReactNode }) => <p className="empty">{children}</p>;
export const Problem = ({ message }: { message: string | null }) => (message ? <p className="problem">{message}</p> : null);

export const Flags = ({ u }: { u: { infraTouching: boolean; securityTouching: boolean; guardrailTripped: boolean; needsHuman: boolean } }) => (
  <>
    {u.infraTouching && <Chip value="infra" tone="warn" />}
    {u.securityTouching && <Chip value="security" tone="warn" />}
    {u.guardrailTripped && <Chip value="guardrail" tone="bad" />}
    {u.needsHuman && <Chip value="needs human" tone="warn" />}
  </>
);

const PATHS: Record<string, string> = {
  work: "M4 6h16M4 12h10M4 18h13",
  inbox: "M4 13l2.5-8h11L20 13v6H4v-6zm0 0h5a3 3 0 006 0h5",
  layers: "M12 3l9 5-9 5-9-5 9-5zm-9 9l9 5 9-5M3 16l9 5 9-5",
  pulse: "M3 12h4l3-8 4 16 3-8h4",
  shield: "M12 3l8 3v6c0 4.5-3.4 8-8 9-4.6-1-8-4.500-8-9V6l8-3zm-3 9l2 2 4-4",
  chart: "M5 20V10m7 10V4m7 16v-7",
  sun: "M12 4V2m0 20v-2m8-8h2M2 12h2m13.700-5.700l1.400-1.400M4.900 19.100l1.400-1.400m0-11.400L4.900 4.900m14.200 14.200l-1.400-1.400M12 8a4 4 0 100 8 4 4 0 000-8z",
  moon: "M20 14.500A8 8 0 119.500 4a6.500 6.500 0 0010.500 10.500z",
  plus: "M12 5v14M5 12h14",
  out: "M15 4h4v16h-4M10 8l-4 4 4 4m-4-4h10",
  search: "M11 4a7 7 0 105 12l4 4M11 4a7 7 0 015 12",
  plug: "M9 3v5m6-5v5M6 8h12v4a6 6 0 01-12 0V8zm6 10v3",
  flow: "M5 4h5v5H5zM14 15h5v5h-5zM7.500 9v6.500a2 2 0 002 2H14",
  arrow: "M5 12h14m-5-5l5 5-5 5",
  link: "M9 7H6a5 5 0 000 10h3m6-10h3a5 5 0 010 10h-3M8 12h8",
};

export const Icon = ({ name, size = 18 }: { name: keyof typeof PATHS | string; size?: number }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={PATHS[name]} />
  </svg>
);
