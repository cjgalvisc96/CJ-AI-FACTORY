# Observability

## What is collected

| Signal | From | To |
|--------|------|----|
| Work metrics | every process, through OpenTelemetry: `factory.llm.tokens`, `factory.llm.cost`, `factory.llm.calls`, `factory.stage.duration`, `factory.events` | the collector, then Prometheus |
| Traces | API and workers through OpenTelemetry | the collector, then Tempo |
| Logs | every process through OpenTelemetry, with the trace each line belongs to; also JSON lines on stdout | the collector, then Loki |
| Process metrics | API (`factory_api_requests_total`, `factory_api_request_seconds`), workers (`factory_worker_messages_total`), KEDA, kube-state-metrics | scraped by Prometheus |
| Per-request figures | tokens and cost of each use case | Aurora, shown on the GUI's Insights page and used for budgets |
| Audit | every model exchange | S3 with object lock |

## The pipeline

Every factory process exports the three signals over OTLP to one OpenTelemetry collector in
the `monitoring` namespace (`OTEL_EXPORTER_OTLP_ENDPOINT`). The code knows nothing else:
where a signal is kept is the collector's configuration
(`repos/gitops-factory/clusters/factory-dev/otel-collector.yaml`).

| Signal | Locally | On AWS |
|--------|---------|--------|
| Metrics | Prometheus scrapes the collector | Amazon Managed Prometheus |
| Traces | Tempo | X-Ray |
| Logs | Loki | CloudWatch Logs |

Grafana has all three as data sources and links them: from a trace to its log lines, and from
a log line to its trace. Work metrics carry stage, model and outcome, never a use case id;
the figures of one request come from the Insights page.

## Dashboards

Grafana is deployed by Argo CD with a provisioned dashboard, *CJ AI Factory*: messages handled
per worker, API requests by status, agent replicas, sandbox jobs, firing alerts and memory by
namespace, then the work itself: requests received, model spend, model calls, decisions by
people, tokens by model, spend by stage, stage duration and results, events, and the
warnings and errors of every process.

![Grafana dashboard](../screenshots/grafana-dashboard.png)

Traces and logs are read in Grafana's Explore: a trace shows every call one request made, and
each log line links to the trace it was written in.

![A trace of one API request](../screenshots/grafana-trace.png)
![Logs of the agents](../screenshots/grafana-logs.png)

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
