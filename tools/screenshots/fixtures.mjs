import { readFileSync } from "node:fs";
// Recorded-shape data for previewing the GUI without a running factory (FIXTURES=1).
// It mirrors a real local run: one request promoted to staging and waiting at the prod gate.
const now = Date.now();
const at = (minutesAgo) => new Date(now - minutesAgo * 60000).toISOString();
const DIGEST = "sha256:75f57560d4631f0c2b9a";

const base = { source: "gui", requester: "admin@factory.local", project: "demo-app", environments: ["dev", "test", "staging", "prod"], needsHuman: false, infraTouching: false, securityTouching: false, guardrailTripped: false, links: {}, facts: {}, tokensUsed: 0 };
const useCases = [
  { ...base, id: "uc-20261209192825-e7fc1f", title: "Show the release version in the page footer", description: "Operators want to see which build is running.\n- The home page footer shows the version\n- The health endpoint keeps reporting it", status: "RELEASING", stage: "release", environment: "staging", waitingForApproval: true, tokensUsed: 66, createdAt: at(41), updatedAt: at(17),
    links: { ticket: "#", pullRequest: "#", "deployment:dev": "#", "deployment:test": "#", "deployment:staging": "#" } },
  { ...base, id: "uc-20261209193310-167557", title: "[high] DemoAppHighErrorRate", description: "5xx rate above 5% for 10 minutes on demo-app in dev", source: "ops", requester: "ops-triage", status: "IMPLEMENTING", stage: "implement", environment: "factory", waitingForApproval: false, tokensUsed: 48, createdAt: at(12), updatedAt: at(1) },
  { ...base, id: "uc-20261209190102-a41b07", title: "Add a /ready endpoint", description: "The platform needs a readiness probe.", requester: "approver@factory.local", status: "SPECIFYING", stage: "spec", environment: "factory", waitingForApproval: true, infraTouching: true, createdAt: at(75), updatedAt: at(52) },
  { ...base, id: "uc-20261208101500-77c0de", title: "Greet returning visitors", description: "Welcome back on a second visit.", requester: "viewer@factory.local", status: "RECEIVED", stage: null, environment: null, waitingForApproval: false, tokensUsed: 0, createdAt: at(3), updatedAt: at(3) },
  { ...base, id: "uc-20261209184410-0b9d2c", title: "Add a dark mode toggle to the home page", description: "A toggle in the header.", status: "REJECTED", stage: "release", environment: "dev", waitingForApproval: false, createdAt: at(95), updatedAt: at(58) },
];

const run = (stage, environment, minutes, summary, extra = {}) => ({ stage, environment, attempt: 1, status: "SUCCEEDED", summary, output: { degraded: environment === "factory" }, startedAt: at(minutes), endedAt: at(minutes - 0.6), ...extra });
const entry = (minutes, kind, actor, message, data = {}) => ({ at: at(minutes), kind, actor, message, data });
const gate = (stage, environment, mode, status, minutes, extra = {}) => ({ id: `gate-${stage}-${environment}`, useCaseId: useCases[0].id, title: useCases[0].title, stage, environment, mode, status, context: {}, summary: { summary: "" }, decidedBy: status === "PENDING" ? null : "policy", decidedAt: status === "PENDING" ? null : at(minutes), feedback: "", targetStage: null, createdAt: at(minutes), ...extra });

const detail = {
  ...useCases[0],
  runs: [
    run("intake", "factory", 40, "Ticket #3: Show the release version in the page footer"),
    run("spec", "factory", 39, "Spec with 3 acceptance criteria"),
    run("implement", "factory", 38, "PR #4 is green after 1 attempt(s)", { endedAt: at(31) }),
    run("verify", "factory", 30, "Verification concerns on PR #4 with 1 finding(s)"),
    run("review", "factory", 29.5, "PR #4 was merged by admin", { endedAt: at(28.8) }),
    run("release", "dev", 28, `dev runs ${DIGEST.slice(0, 19)}`, { endedAt: at(25) }),
    run("release", "test", 24, `test runs ${DIGEST.slice(0, 19)}`, { endedAt: at(21) }),
    run("release", "staging", 20, `staging runs ${DIGEST.slice(0, 19)}`, { endedAt: at(17.5) }),
  ],
  gates: [
    gate("intake", "factory", "AUTO", "APPROVED", 39.5), gate("spec", "factory", "NOTIFY", "APPROVED", 38.5),
    gate("implement", "factory", "AUTO", "APPROVED", 30.5), gate("verify", "factory", "APPROVAL", "APPROVED", 29.6, { decidedBy: "approver@factory.local" }),
    gate("review", "factory", "AUTO", "APPROVED", 28.7),
    gate("release", "dev", "AUTO", "APPROVED", 28.5), gate("release", "test", "AUTO", "APPROVED", 24.5),
    gate("release", "staging", "NOTIFY", "APPROVED", 20.5),
    gate("release", "prod", "APPROVAL", "PENDING", 17, { summary: { summary: "Verification concerns on PR #4 with 1 finding(s)" }, canDecide: true }),
  ],
  timeline: [
    entry(41, "usecase.received", "admin@factory.local", "Received from gui"),
    ...["intake", "spec", "implement", "verify"].flatMap((s, i) => [
      entry(40 - i * 3, "stage.started", `agent:${s}`, `${s} started (factory, attempt 1)`, { stage: s }),
      entry(39.4 - i * 3, "stage.succeeded", `agent:${s}`, `${s} finished`, { stage: s }),
      entry(39.2 - i * 3, "gate.auto", "policy", `${s}/factory approved by policy (${s === "spec" ? "NOTIFY" : "AUTO"})`),
    ]),
    ...["dev", "test", "staging"].flatMap((e, i) => [
      entry(28.5 - i * 4, "gate.auto", "policy", `release/${e} approved by policy (${e === "staging" ? "NOTIFY" : "AUTO"})`),
      entry(28 - i * 4, "stage.started", "agent:release", `release started (${e}, attempt 1)`),
      entry(25 - i * 4, "stage.succeeded", "agent:release", `${e} runs ${DIGEST.slice(0, 19)}`),
    ]),
    entry(17, "gate.pending", "policy", "release/prod is waiting for a human approval"),
  ],
};

const deployment = (minutes) => ({ digest: DIGEST, useCaseId: useCases[0].id, commit: "4c1e9aa", at: at(minutes) });
const { catalog, triggers } = JSON.parse(readFileSync(new URL("./fixtures-catalog.json", import.meta.url), "utf8"));
const connection = (id, kind, name, settings, lastStatus, minutes) => ({ id, kind, name, settings, enabled: true, createdBy: "admin@factory.local", createdAt: at(300), lastStatus, lastCheckedAt: minutes ? at(minutes) : null });
const text = "{{title}} · {{type}}\n{{url}}";
const routes = {
  "/integrations/catalog": catalog,
  "/integrations": [
    connection("int-chat", "slack", "Team channel", {}, "ok: message posted", 42),
    connection("int-board", "jira", "Ops board", { base_url: "https://example.atlassian.net", email: "factory@example.com", project_key: "OPS" }, "", 0),
    connection("int-code", "github", "Product issues", { api_url: "https://api.github.com", repository: "example/shop" }, "failed: refused with HTTP 401: Bad credentials", 8),
  ],
  "/workflows/triggers": triggers,
  "/workflows": [
    { id: "wf-1", name: "Ask the team when a decision is needed", trigger: "approval.requested", conditions: { environment: "prod" }, steps: [{ integrationId: "int-chat", action: "post_message", params: { text } }], enabled: true, createdBy: "admin@factory.local", createdAt: at(200) },
    { id: "wf-2", name: "Track failures on the board", trigger: "stage.failed", conditions: {}, steps: [{ integrationId: "int-board", action: "create_issue", params: {} }, { integrationId: "int-chat", action: "post_message", params: { text } }], enabled: true, createdBy: "admin@factory.local", createdAt: at(190) },
    { id: "wf-3", name: "Open an issue for every finding", trigger: "finding.detected", conditions: {}, steps: [{ integrationId: "int-code", action: "create_issue", params: {} }], enabled: false, createdBy: "admin@factory.local", createdAt: at(180) },
  ],
  "/workflows/deliveries": [
    { id: "d1", workflowId: "wf-1", workflowName: "Ask the team when a decision is needed", eventType: "approval.requested", useCaseId: useCases[0].id, at: at(17), ok: true, steps: [{ integration: "Team channel", action: "post_message", ok: true, detail: "message posted" }] },
    { id: "d2", workflowId: "wf-2", workflowName: "Track failures on the board", eventType: "stage.failed", useCaseId: "", at: at(40), ok: false, steps: [{ integration: "Ops board", action: "create_issue", ok: false, detail: "refused with HTTP 401: token expired" }] },
  ],
  "/me": { id: "admin@factory.local", groups: ["admins", "approvers", "prod-approvers"], admin: true, environment: "dev" },
  "/usecases": useCases,
  "/approvals": [detail.gates[7], { ...gate("spec", "factory", "APPROVAL", "PENDING", 52, { canDecide: true, context: { infraTouching: true }, summary: { summary: "Spec with 2 acceptance criteria and 1 infrastructure change" } }), id: "gate-ready", useCaseId: useCases[2].id, title: useCases[2].title }],
  "/environments": ["dev", "test", "staging", "prod"].map((e, i) => ({ project: "demo-app", environment: e, application: `demo-app-${e}`, healthUrl: `http://demo-${e}.cjf.localtest.me/healthz`, consoleUrl: "#", current: e === "prod" ? null : deployment(25 - i * 4), history: e === "prod" ? [] : [deployment(25 - i * 4)] })),
  "/findings": [
    { id: "f1", source: "alertmanager", severity: "high", category: "availability", title: "DemoAppHighErrorRate", summary: "5xx above 5%", project: "demo-app", environment: "dev", at: at(13), actionable: true, correlatedUseCase: useCases[0].id, correlatedDigest: DIGEST, useCaseId: useCases[1].id },
    { id: "f2", source: "alertmanager", severity: "low", category: "performance", title: "DemoAppSlowResponses", summary: "p95 above 800 ms", project: "demo-app", environment: "test", at: at(13), actionable: false, correlatedUseCase: useCases[0].id, correlatedDigest: DIGEST, useCaseId: null },
  ],
  "/autonomy": { killSwitch: false, matrix: [["intake", "factory", "AUTO"], ["spec", "factory", "NOTIFY"], ["implement", "factory", "AUTO"], ["verify", "factory", "APPROVAL"], ["review", "factory", "AUTO"], ["release", "dev", "AUTO"], ["release", "test", "AUTO"], ["release", "staging", "NOTIFY"], ["release", "prod", "APPROVAL"]].map(([stage, environment, mode]) => ({ stage, environment, mode })) },
  "/policies": [{ id: "p1", description: "Everything may run unless the kill switch is on", statement: 'permit (principal, action == Factory::Action::"run", resource)\nunless { context.killSwitch };' }],
  "/metrics/summary": {
    kpis: { total: 5, byStatus: { RELEASING: 1, IMPLEMENTING: 1, SPECIFYING: 1, MONITORING: 1, REJECTED: 1 }, leadTimeSecondsAvg: 1440, stageSecondsAvg: { intake: 22, spec: 31, implement: 410, verify: 38, review: 95, release: 170 }, firstPassImplementRate: 1, reworkRate: 0, changeFailureRate: 0, tokensPerUseCaseAvg: 62, waitingForApproval: 2 },
    tokens: [["intake", 40], ["spec", 96], ["implement", 61], ["verify", 52]].map(([stage, n]) => ({ stage, model: "default", tokensIn: n, tokensOut: Math.round(n / 3), calls: 2 })),
    currency: "USD",
    requests: useCases.slice(0, 3).map((u, i) => ({ useCaseId: u.id, title: u.title, status: u.status, cost: [0.0191, 0.0074, 0.0012][i], models: [{ model: "us.anthropic.claude-sonnet-4-5-20250929-v1:0", tokensIn: 4200 - i * 1500, tokensOut: 380 - i * 120, calls: 3 - i, cost: [0.0183, 0.0066, 0.0012][i] }, ...(i < 2 ? [{ model: "us.anthropic.claude-haiku-4-5-20251001-v1:0", tokensIn: 600, tokensOut: 40, calls: 1, cost: 0.0008 }] : [])] })),
    queues: { "agent-tasks-intake": 0, "agent-tasks-spec": 0, "agent-tasks-coding": 1, "agent-tasks-verification": 0, "agent-tasks-release": 0, "approval-requests": 0 },
  },
};

export async function mock(context) {
  await context.route("**/api/v1/**", (route) => {
    const path = new URL(route.request().url()).pathname.replace("/api/v1", "");
    if (path === "/auth/config") return route.fulfill({ json: { issuer: "http://sso.invalid/realms/factory", clientId: "preview" } });
    if (path.startsWith("/usecases/")) return route.fulfill({ json: { ...detail, ...(useCases.find((u) => path.endsWith(u.id)) ?? {}), ...(path.endsWith(detail.id) ? {} : { runs: detail.runs.slice(0, 2), gates: [], timeline: detail.timeline.slice(0, 4) }) } });
    return routes[path] ? route.fulfill({ json: routes[path] }) : route.fulfill({ status: 404, json: { message: "not in fixtures" } });
  });
}
