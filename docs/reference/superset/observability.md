(reference-superset-observability)=

# Observability

Reference for the telemetry Superset exposes over its observability relations. For setup instructions, see {ref}`Observe Superset <how-to-superset-observe-superset>`.

## Metrics endpoint

What a unit exports depends on the application's `charm-function`:

| Application | Exporter | Port | Content |
|---|---|---|---|
| UI (`app-gunicorn`) | StatsD exporter | 9102 | Superset application metrics, emitted by the workload over UDP on port 9125 and translated to Prometheus format |
| Worker (`worker`) | StatsD exporter | 9102 | Counters from the task bodies the worker runs, such as `superset_reports_scheduler`, `superset_prune_logs` and `superset_prune_query` |
| Worker (`worker`) | Celery exporter | 9103 | Celery worker, queue and per-task metrics, read from the Redis broker |
| Beat (`beat`) | None | - | The scheduler only puts tasks on the broker; the tasks report from the worker that runs them |

A beat application publishes no scrape job, so relating its `metrics-endpoint` to Prometheus adds no target.

## Metric namespaces

| Prefix | Source | Examples |
|---|---|---|
| `superset_*` | Superset StatsD logger | `superset_welcome`, `superset_log`, `superset_DashboardRestApi_get_success`, `superset_ChartDataRestApi_data_time_count`, `superset_sqllab_query_time_executing_query_sum` |
| `celery_*` | Celery exporter on worker units | `celery_worker_up`, `celery_queue_length`, `celery_active_worker_count`, `celery_task_received_total`, `celery_task_succeeded_total`, `celery_task_runtime` |

Superset's REST API metrics follow the pattern `superset_<ApiClass>_<endpoint>_<outcome>` for counters and `superset_<ApiClass>_<endpoint>_time_<sum\|count>` for timings, so per-endpoint latency is the ratio of the two.

## Grafana dashboard

The `grafana-dashboard` relation ships the **Superset / Health, Availability & Performance** dashboard, organised in these rows:

| Row | Panels |
|---|---|
| Service health | Selected scrape targets, Celery workers online versus reported, Celery worker status by hostname |
| Availability indicators | Superset activity, dashboard API requests, chart data API requests, MCP tool calls per second, MCP tool calls grouped by category |
| Performance | Server-side timings, dashboard and chart components, SQL Lab execution and fetching, chart data by Juju unit |
| Additional latency series | Exporter summary quantiles per series |
| Active HTTP availability | HTTP probe status and duration, which need live probes |
| Error logs | Separate panels for UI, worker, and MCP errors |

The dashboard filters on Juju topology, so it works per model, application, and unit.

## Alert rules

Three Prometheus alert rules load automatically over the `metrics-endpoint` relation:

| Alert | Severity | Condition |
|---|---|---|
| `SupersetDown` | critical | No Superset instance has served the welcome endpoint for 2 minutes. |
| `SupersetHalfOrMoreDown` | high | Half or more of the Superset instances have stopped serving for 2 minutes. |
| `WorkersDown` | critical | No Celery worker has reported as up for 2 minutes. |

```{note}
The availability rules are traffic-derived: they measure requests served rather
than a health endpoint, so a deployment with no user traffic at all can trigger
`SupersetDown`. Take that into account when tuning thresholds for a deployment
that is idle for long periods.
```

## Logs

The `logging` relation forwards the workload logs of every related application to Loki, labeled with Juju topology. The workload also writes a rotated application log to `/var/log/superset.log` inside the container.
