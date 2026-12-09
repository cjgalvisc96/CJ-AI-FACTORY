# Observability

## What is collected

| Signal | From | To |
|--------|------|----|
| Metrics | API (`factory_api_requests_total`, `factory_api_request_seconds`), workers (`factory_worker_messages_total`), KEDA, kube-state-metrics | Prometheus in the factory cluster |
| Traces | API and workers through OpenTelemetry | the OpenTelemetry collector |
| Logs | JSON lines on stdout | the cluster's log pipeline; CloudWatch log groups with retention on AWS |
| Business metrics | token usage and stage durations | Aurora, shown on the GUI's Insights page |
| Audit | every model exchange | S3 with object lock |

## Dashboards

Grafana is deployed by Argo CD with a provisioned dashboard, *CJ AI Factory*: messages handled
per worker, API requests by status, agent replicas, sandbox jobs, firing alerts and memory by
namespace.

![Grafana dashboard](../screenshots/grafana-dashboard.png)

The GUI's Insights page shows the delivery KPIs.

![Insights page](../screenshots/gui-insights.png)

## Alerts close the loop

Alertmanager posts to the channel adapters at `/channels/alertmanager` with the shared secret
as a bearer token. Each firing alert becomes an `alert.fired` event. Ops triage deduplicates
it, correlates it with the deployment ledger using the `project` and `environment` labels, and
opens a use case when it is actionable. On AWS, GuardDuty, Inspector, Security Hub, Config and
CloudWatch alarm events reach the same queue through an EventBridge rule.

To try it locally:

```bash
curl -X POST http://channels.cjf.localtest.me/channels/alertmanager \
  -H "Authorization: Bearer $SECRET" -H 'Content-Type: application/json' \
  -d '{"alerts":[{"status":"firing",
        "labels":{"alertname":"HighErrorRate","severity":"high","project":"demo-app","environment":"dev"},
        "annotations":{"summary":"5xx above 5% for 10 minutes"}}]}'
```

## Where to look

| Question | Place |
|----------|-------|
| where is this use case and why | GUI, Work: the request's track, gates and history |
| what did the workflow do | Step Functions execution named after the use case id |
| what did an agent do | logs of `deploy/<agent>` in `factory-agents`, filtered by `useCaseId` |
| what did the model see and say | audit bucket, prefix of the agent |
| is a queue stuck | Insights page (queue depth) or the dead-letter queue alarm |
| why did a release stop | the stage run summary, then the Rollout and its AnalysisRun in the application cluster |
