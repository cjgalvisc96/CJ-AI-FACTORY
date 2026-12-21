// Captures the documentation screenshots from the running local factory.
// Usage: node capture.mjs [name-prefix ...]   (no arguments: everything)
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { mock } from "./fixtures.mjs";

const env = process.env;
const OUT = env.OUT ?? "../../docs/screenshots";
const FACTORY = env.FACTORY_URL ?? "http://factory.cjf.localtest.me";
const GITEA = env.GITEA_URL ?? "http://gitea.cjf.localtest.me";
const ARGOCD = env.ARGOCD_URL ?? "http://argocd.cjf.localtest.me";
const GRAFANA = env.GRAFANA_URL ?? "http://grafana.cjf.localtest.me";
const TICKETS = env.TICKETS_URL ?? "http://tickets.cjf.localtest.me";
const DEMO = env.DEMO_URL ?? "http://demo-dev.cjf.localtest.me";
const only = process.argv.slice(2);
const wanted = (name) => only.length === 0 || only.some((prefix) => name.startsWith(prefix));
mkdirSync(OUT, { recursive: true });

const browser = await chromium.launch();
const failures = [];

async function session(viewport = { width: 1440, height: 900 }) {
  const context = await browser.newContext({ viewport, deviceScaleFactor: 1.5 });
  // FIXTURES=1 previews the GUI from recorded-shape data when no factory is running.
  if (env.FIXTURES) await mock(context);
  return context.newPage();
}

async function shot(page, name, { fullPage = false, settle = 800 } = {}) {
  await page.waitForLoadState("networkidle").catch(() => {});
  await page.waitForTimeout(settle);
  await page.screenshot({ path: `${OUT}/${name}.png`, fullPage });
  console.log(`captured ${name}`);
}

async function group(prefix, run) {
  if (!wanted(prefix)) return;
  try {
    await run();
  } catch (error) {
    failures.push(`${prefix}: ${error.message.split("\n")[0]}`);
    console.error(`FAILED ${prefix}: ${error.message.split("\n")[0]}`);
  }
}

// Connects sample systems for the pictures and returns the function that removes them again.
// Only the Git one is real (it points at the local Git server); the others are never called.
async function seedIntegrations(page) {
  const basic = `Basic ${Buffer.from(`${env.GITEA_USER}:${env.GITEA_PASSWORD}`).toString("base64")}`;
  const gitea = (method, path, data) => page.request.fetch(`${GITEA}/api/v1${path}`, { method, headers: { Authorization: basic }, data });
  const tokenName = `screenshots-${Date.now()}`;
  const pat = (await (await gitea("POST", `/users/${env.GITEA_USER}/tokens`, { name: tokenName, scopes: ["write:issue", "read:repository"] })).json()).sha1;
  const token = await page.evaluate(() => JSON.parse(sessionStorage.getItem("factory.session")).access);
  const api = async (method, path, data) => {
    const response = await page.request.fetch(`${FACTORY}/api/v1${path}`, { method, headers: { Authorization: `Bearer ${token}` }, data });
    return response.status() === 204 ? null : response.json();
  };
  const text = "{{title}} needs a decision at {{stage}} ({{environment}})\n{{url}}";
  const chat = await api("POST", "/integrations", { kind: "slack", name: "Team channel", settings: { webhook_url: "https://hooks.slack.com/services/T000/B000/sample" } });
  const board = await api("POST", "/integrations", { kind: "jira", name: "Ops board", settings: { base_url: "https://example.atlassian.net", email: "factory@example.com", api_token: "sample", project_key: "OPS" } });
  const code = await api("POST", "/integrations", { kind: "github", name: "Local Git issues", settings: { api_url: `${GITEA}/api/v1`, repository: "factory/gitops-demo", token: pat } });
  const workflows = [
    // Off: these two point at systems that do not exist.
    await api("POST", "/workflows", { name: "Ask the team when production needs a decision", trigger: "approval.requested", conditions: { environment: "prod" }, steps: [{ integrationId: chat.id, action: "post_message", params: { text } }], enabled: false }),
    await api("POST", "/workflows", { name: "Track failures on the board", trigger: "stage.failed", steps: [{ integrationId: board.id, action: "create_issue", params: {} }, { integrationId: chat.id, action: "post_message", params: {} }], enabled: false }),
    await api("POST", "/workflows", { name: "Open an issue when a request is stopped", trigger: "usecase.rejected", steps: [{ integrationId: code.id, action: "create_issue", params: { title: "Stopped: {{title}}" } }] }),
  ];
  await api("POST", `/integrations/${code.id}/test`);
  await api("POST", `/workflows/${workflows[2].id}/test`);
  await page.waitForTimeout(12000);
  return async () => {
    for (const w of workflows) await api("DELETE", `/workflows/${w.id}`);
    for (const i of [chat, board, code]) await api("DELETE", `/integrations/${i.id}`);
    const issues = await (await gitea("GET", "/repos/factory/gitops-demo/issues?state=open&type=issues")).json();
    for (const issue of issues.filter((i) => /^(Stopped: )?Test from the factory$/.test(i.title))) await gitea("PATCH", `/repos/factory/gitops-demo/issues/${issue.number}`, { state: "closed" });
    await gitea("DELETE", `/users/${env.GITEA_USER}/tokens/${tokenName}`);
  };
}

await group("gui", async () => {
  const page = await session();
  await page.goto(FACTORY);
  await page.waitForSelector(".login button");
  await shot(page, "gui-login");
  if (env.FIXTURES) {
    // No single sign-on to visit: hand the page a session and let the mocked API answer.
    await page.evaluate(() => sessionStorage.setItem("factory.session", JSON.stringify({ access: "preview", expires: Date.now() + 3600e3 })));
    await page.reload();
  } else {
    await page.click(".login button");
    await page.waitForSelector("#kc-login");
    await shot(page, "sso-login");
    await page.fill("#username", env.FACTORY_EMAIL);
    await page.fill("#password", env.FACTORY_PASSWORD);
    await page.click("#kc-login");
  }
  await page.waitForSelector(".worklist .item");
  await page.waitForSelector(".track");
  await shot(page, "gui-work");

  await page.click("text=New request");
  await page.click(".examples button >> nth=1");
  await shot(page, "gui-new-request");
  await page.click(".dialog >> text=Cancel");

  // The request that travelled furthest has the richest pipeline; one that waits shows a decision.
  const [detail, waiting, reviewing] = await page.evaluate(async () => {
    const token = JSON.parse(sessionStorage.getItem("factory.session")).access;
    const list = await (await fetch("/api/v1/usecases", { headers: { Authorization: `Bearer ${token}` } })).json();
    const rank = ["RECEIVED", "TRIAGING", "SPECIFYING", "IMPLEMENTING", "VERIFYING", "REVIEWING", "REJECTED", "FAILED", "RELEASING", "MONITORING"];
    const open = (u) => u.waitingForApproval && !["REJECTED", "FAILED", "MONITORING"].includes(u.status);
    const review = list.find((u) => u.status === "REVIEWING")?.id;
    return [list.sort((a, b) => rank.indexOf(b.status) - rank.indexOf(a.status))[0]?.id, list.find(open)?.id, review];
  });
  if (reviewing) {
    await page.goto(`${FACTORY}/#/usecases/${reviewing}`);
    await page.waitForSelector(".track .station");
    await shot(page, "gui-request-review");
  }
  if (waiting) {
    await page.goto(`${FACTORY}/#/usecases/${waiting}`);
    await page.waitForSelector(".callout");
    await shot(page, "gui-request-gate");
  }
  if (detail) {
    await page.goto(`${FACTORY}/#/usecases/${detail}`);
    await page.waitForSelector(".track .station");
    await shot(page, "gui-request");
    await page.click(".track .station >> nth=2");
    await page.locator(".panel details summary").click().catch(() => {});
    await shot(page, "gui-request-step");
    await page.locator("details.history summary").click();
    await page.locator("details.history").scrollIntoViewIfNeeded();
    await shot(page, "gui-request-history");
    await page.click(".rail-foot button >> nth=0");
    await page.goto(`${FACTORY}/#/usecases/${detail}`);
    await shot(page, "gui-work-dark");
    await page.click(".rail-foot button >> nth=0");
  }
  // Decide and Running are filters of Work, not pages of their own.
  await page.goto(`${FACTORY}/#/`);
  await page.click(".filters >> text=Needs a decision");
  await shot(page, "gui-work-decide");
  await page.click(".filters >> text=Running");
  await page.waitForSelector(".grid.envs .card");
  await shot(page, "gui-running");

  const cleanUp = env.FIXTURES ? async () => {} : await seedIntegrations(page);
  try {
    await page.goto(`${FACTORY}/#/integrations`);
    await page.waitForSelector(".connection");
    await shot(page, "gui-integrations", { fullPage: true });
    await page.click(".kind >> text=Jira");
    await shot(page, "gui-integration-connect");
    await page.click(".dialog >> text=Cancel");
    await page.goto(`${FACTORY}/#/workflows`);
    await page.waitForSelector(".pipeline");
    await shot(page, "gui-workflows", { fullPage: true });
    await page.locator(".workflow >> text=Edit").nth(1).click();
    await shot(page, "gui-workflow-editor");
    await page.click(".dialog >> text=Cancel");
  } finally {
    await cleanUp();
  }

  for (const [route, name, selector] of [
    ["/findings", "gui-findings", "table"],
    ["/governance", "gui-governance", "table"],
    ["/insights", "gui-insights", ".tiles"],
  ]) {
    await page.goto(`${FACTORY}/#${route}`);
    await page.waitForSelector(selector);
    if (name === "gui-governance") await page.locator("details summary").first().click().catch(() => {});
    await shot(page, name, { fullPage: true, settle: 1500 });
  }
  await page.context().close();
});

await group("gitea", async () => {
  const page = await session();
  await page.goto(`${GITEA}/user/login`);
  await page.fill("input[name=user_name]", env.GITEA_USER);
  await page.fill("input[name=password]", env.GITEA_PASSWORD);
  await Promise.all([page.waitForNavigation(), page.click("form button.primary, form button[type=submit]")]);
  await page.goto(`${GITEA}/factory`);
  await shot(page, "gitea-repos");

  const basic = `Basic ${Buffer.from(`${env.GITEA_USER}:${env.GITEA_PASSWORD}`).toString("base64")}`;
  const api = async (path) => (await page.request.get(`${GITEA}/api/v1${path}`, { headers: { Authorization: basic } })).json();
  const pulls = await api("/repos/factory/demo-app/pulls?state=all&sort=recentupdate");
  const pull = pulls.find((p) => p.merged) ?? pulls[0];
  if (pull) {
    await page.goto(pull.html_url);
    await shot(page, "gitea-pull-request", { fullPage: true });
    await page.goto(`${pull.html_url}/files`);
    await shot(page, "gitea-pull-request-diff");
  }
  await page.goto(`${GITEA}/factory/demo-app/actions`);
  await shot(page, "gitea-actions");
  const run = page.locator('a[href*="/actions/runs/"]').first();
  if (await run.count()) {
    await run.click();
    await page.waitForTimeout(2500);
    await shot(page, "gitea-actions-run");
  }
  await page.goto(`${GITEA}/factory/gitops-demo/commits/branch/main`);
  await shot(page, "gitea-gitops-commits");
  const releases = await api("/repos/factory/gitops-demo/pulls?state=all");
  if (releases[0]) {
    await page.goto(`${releases[0].html_url}/files`);
    await shot(page, "gitea-release-pull-request");
  }
  await page.context().close();
});

await group("argocd", async () => {
  const page = await session({ width: 1600, height: 1000 });
  await page.goto(`${ARGOCD}/login`);
  await page.fill("input.argo-field >> nth=0", env.ARGOCD_USER);
  await page.fill("input[type=password]", env.ARGOCD_PASSWORD);
  await page.click("button[type=submit]");
  await page.waitForURL(/applications/);
  await page.goto(`${ARGOCD}/applications?view=list`);
  await page.waitForSelector(".applications-list, .argo-table-list");
  await shot(page, "argocd-applications", { fullPage: true, settle: 2500 });
  for (const [app, name] of [
    ["demo-app-dev", "argocd-demo-app"],
    ["factory-factory-dev", "argocd-factory"],
    ["root-factory-dev", "argocd-root-factory"],
  ]) {
    await page.goto(`${ARGOCD}/applications/argocd/${app}?view=tree`);
    await page.waitForSelector(".application-resource-tree, .application-details");
    await shot(page, name, { settle: 3500 });
  }
  await page.goto(`${ARGOCD}/settings/clusters`);
  await shot(page, "argocd-clusters", { settle: 2000 });
  await page.context().close();
});

await group("grafana", async () => {
  const page = await session();
  await page.goto(`${GRAFANA}/login`);
  await page.fill("input[name=user]", env.GRAFANA_USER);
  await page.fill("input[name=password]", env.GRAFANA_PASSWORD);
  await page.click("button[type=submit]");
  await page.waitForURL((url) => !url.pathname.startsWith("/login"));
  // The dashboard scrolls inside the page, so the window is made as tall as the dashboard.
  await page.setViewportSize({ width: 1440, height: 2060 });
  await page.goto(`${GRAFANA}/d/factory/cj-ai-factory?orgId=1&from=now-3h&to=now&kiosk`);
  await shot(page, "grafana-dashboard", { settle: 8000 });
  await page.setViewportSize({ width: 1440, height: 900 });

  const basic = `Basic ${Buffer.from(`${env.GRAFANA_USER}:${env.GRAFANA_PASSWORD}`).toString("base64")}`;
  const explore = (datasource, type, query) =>
    `${GRAFANA}/explore?orgId=1&schemaVersion=1&panes=${encodeURIComponent(JSON.stringify({ a: { datasource, queries: [{ refId: "A", datasource: { type, uid: datasource }, ...query }], range: { from: "now-3h", to: "now" } } }))}`;
  // A request to the API that did real work makes the most readable trace.
  const search = await page.request.get(`${GRAFANA}/api/datasources/proxy/uid/tempo/api/search?limit=50&q=${encodeURIComponent('{resource.service.name="factory-api" && name=~"POST.*"}')}`, { headers: { Authorization: basic } });
  const trace = ((await search.json()).traces ?? []).sort((a, b) => (b.durationMs ?? 0) - (a.durationMs ?? 0))[0];
  if (trace) {
    await page.goto(explore("tempo", "tempo", { queryType: "traceql", query: trace.traceID }));
    await shot(page, "grafana-trace", { settle: 5000 });
  }
  await page.goto(explore("loki", "loki", { expr: '{service_namespace="factory", service_name=~"factory-(intake|spec|coding|verification|release)"}', queryType: "range" }));
  await shot(page, "grafana-logs", { settle: 5000 });
  await page.context().close();
});

await group("kanboard", async () => {
  const page = await session();
  const rpc = async (method, params = {}) => {
    const basic = `Basic ${Buffer.from(`jsonrpc:${env.KANBOARD_TOKEN}`).toString("base64")}`;
    const response = await page.request.post(`${TICKETS}/jsonrpc.php`, { headers: { Authorization: basic }, data: { jsonrpc: "2.0", id: 1, method, params } });
    return (await response.json()).result;
  };
  await page.goto(`${TICKETS}/login`);
  await page.fill("input[name=username]", env.KANBOARD_USER);
  await page.fill("input[name=password]", env.KANBOARD_PASSWORD);
  await Promise.all([page.waitForNavigation(), page.click("form button[type=submit]")]);
  const project = (await rpc("getAllProjects")).find((p) => p.name === "demo-app");
  if (!project) throw new Error("no board for demo-app");
  await page.goto(`${TICKETS}/board/${project.id}`);
  await shot(page, "kanboard-board");
  // A finished ticket carries the whole story: the spec, the verification, the links.
  const columns = await rpc("getColumns", { project_id: project.id });
  const done = columns.find((c) => c.title === "Completed")?.id;
  const closed = await rpc("getAllTasks", { project_id: project.id, status_id: 0 });
  const ticket = closed.find((t) => t.column_id === done) ?? closed[0];
  if (ticket) {
    await page.goto(`${TICKETS}/task/${ticket.id}`);
    await shot(page, "kanboard-ticket", { fullPage: true });
  }
  await page.goto(`${TICKETS}/?controller=TaskListController&action=show&project_id=${project.id}&search=${encodeURIComponent("status:closed")}`);
  await shot(page, "kanboard-closed");
  await page.context().close();
});

await group("demo", async () => {
  const page = await session({ width: 1000, height: 640 });
  await page.goto(DEMO);
  await shot(page, "demo-app");
  await page.context().close();
});

await browser.close();
if (failures.length) {
  console.error(`\n${failures.length} group(s) failed:\n  ${failures.join("\n  ")}`);
  process.exit(1);
}
