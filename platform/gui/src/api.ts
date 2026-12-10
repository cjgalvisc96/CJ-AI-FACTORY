export type UseCase = {
  id: string; title: string; description: string; source: string; requester: string; project: string;
  environments: string[]; status: string; stage: string | null; environment: string | null;
  waitingForApproval: boolean; needsHuman: boolean; infraTouching: boolean; securityTouching: boolean;
  guardrailTripped: boolean; links: Record<string, string>; facts: Record<string, unknown>;
  tokensUsed: number; createdAt: string; updatedAt: string;
};
export type Run = { stage: string; environment: string; attempt: number; status: string; summary: string; output: Record<string, unknown>; startedAt: string; endedAt: string | null };
export type Entry = { at: string; kind: string; actor: string; message: string; data: Record<string, unknown> };
export type Gate = {
  id: string; useCaseId: string; title: string; stage: string; environment: string; mode: string; status: string;
  context: Record<string, unknown>; summary: Record<string, unknown>; decidedBy: string | null; decidedAt: string | null;
  feedback: string; targetStage: string | null; createdAt: string; canDecide?: boolean;
};
export type Detail = UseCase & { runs: Run[]; timeline: Entry[]; gates: Gate[] };
export type Deployment = { digest: string; useCaseId: string; commit: string; at: string };
export type Environment = { project: string; environment: string; application: string; healthUrl: string; consoleUrl: string; current: Deployment | null; history: Deployment[] };
export type Finding = { id: string; source: string; severity: string; category: string; title: string; summary: string; project: string; environment: string; at: string; actionable: boolean; correlatedUseCase: string | null; correlatedDigest: string | null; useCaseId: string | null };
export type Autonomy = { killSwitch: boolean; matrix: { stage: string; environment: string; mode: string }[] };
export type Policy = { id: string; description: string; statement: string };
export type Summary = {
  kpis: { total: number; byStatus: Record<string, number>; leadTimeSecondsAvg: number | null; stageSecondsAvg: Record<string, number>; firstPassImplementRate: number | null; reworkRate: number | null; changeFailureRate: number | null; tokensPerUseCaseAvg: number | null; waitingForApproval: number };
  tokens: { stage: string; model: string; tokensIn: number; tokensOut: number; calls: number }[];
  queues: Record<string, number>;
  currency: string;
  requests: { useCaseId: string; title: string; status: string; cost: number | null; models: { model: string; tokensIn: number; tokensOut: number; calls: number; cost: number | null }[] }[];
};
export type Field = { key: string; label: string; secret: boolean; required: boolean; hint: string; default: string };
export type Kind = { key: string; label: string; description: string; settings: Field[]; actions: { key: string; label: string; fields: Field[] }[]; inboundUrl: string; monitorUrl: string; recordingsUrl: string };
export type Integration = { id: string; kind: string; name: string; settings: Record<string, string>; enabled: boolean; createdBy: string; createdAt: string; lastStatus: string; lastCheckedAt: string | null };
export type IntegrationInput = { kind: string; name: string; settings: Record<string, string>; enabled: boolean };
export type Step = { integrationId: string; action: string; params: Record<string, string> };
export type Workflow = { id: string; name: string; trigger: string; conditions: Record<string, string>; steps: Step[]; enabled: boolean; createdBy: string; createdAt: string };
export type WorkflowInput = Omit<Workflow, "id" | "createdBy" | "createdAt">;
export type Triggers = { triggers: { key: string; label: string }[]; conditions: string[] };
export type Delivery = { id: string; workflowId: string; workflowName: string; eventType: string; useCaseId: string; at: string; ok: boolean; steps: { integration: string; action: string; ok: boolean; detail: string }[] };
export type Me = { id: string; groups: string[]; admin: boolean; environment: string };

const TOKEN_KEY = "factory.token";
export const session = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (token: string) => sessionStorage.setItem(TOKEN_KEY, token),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const token = session.get();
  const response = await fetch(`/api/v1${path}`, {
    method,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    const problem = await response.json().catch(() => ({ message: response.statusText }));
    throw new ApiError(response.status, problem.message ?? response.statusText);
  }
  return (response.status === 204 ? undefined : response.json()) as Promise<T>;
}

export const api = {
  login: async (email: string, password: string) => {
    const result = await call<{ accessToken: string; idToken?: string }>("POST", "/auth/login", { email, password });
    // The ID token carries the e-mail and group claims the API authorises on.
    session.set(result.idToken ?? result.accessToken);
  },
  me: () => call<Me>("GET", "/me"),
  useCases: () => call<UseCase[]>("GET", "/usecases"),
  useCase: (id: string) => call<Detail>("GET", `/usecases/${id}`),
  submit: (body: { title: string; description: string; environments?: string[] }) => call<{ id: string }>("POST", "/usecases", body),
  feedback: (id: string, body: { kind: string; text: string; targetStage?: string | null }) => call<{ result: string }>("POST", `/usecases/${id}/feedback`, body),
  approvals: () => call<Gate[]>("GET", "/approvals"),
  decide: (id: string, body: { decision: string; feedback: string; targetStage?: string | null }) => call<Gate>("POST", `/approvals/${id}/decision`, body),
  environments: () => call<Environment[]>("GET", "/environments"),
  findings: () => call<Finding[]>("GET", "/findings"),
  autonomy: () => call<Autonomy>("GET", "/autonomy"),
  policies: () => call<Policy[]>("GET", "/policies"),
  updatePolicy: (id: string, statement: string) => call<{ id: string }>("PUT", `/policies/${id}`, { statement }),
  killSwitch: (on: boolean) => call<{ on: boolean }>("PUT", "/admin/kill-switch", { on }),
  summary: () => call<Summary>("GET", "/metrics/summary"),
  catalog: () => call<Kind[]>("GET", "/integrations/catalog"),
  integrations: () => call<Integration[]>("GET", "/integrations"),
  saveIntegration: (id: string | null, body: IntegrationInput) => call<Integration>(id ? "PUT" : "POST", id ? `/integrations/${id}` : "/integrations", body),
  deleteIntegration: (id: string) => call<void>("DELETE", `/integrations/${id}`),
  testIntegration: (id: string) => call<{ status: string }>("POST", `/integrations/${id}/test`),
  triggers: () => call<Triggers>("GET", "/workflows/triggers"),
  workflows: () => call<Workflow[]>("GET", "/workflows"),
  saveWorkflow: (id: string | null, body: WorkflowInput) => call<Workflow>(id ? "PUT" : "POST", id ? `/workflows/${id}` : "/workflows", body),
  deleteWorkflow: (id: string) => call<void>("DELETE", `/workflows/${id}`),
  testWorkflow: (id: string) => call<{ status: string }>("POST", `/workflows/${id}/test`),
  deliveries: () => call<Delivery[]>("GET", "/workflows/deliveries"),
};
