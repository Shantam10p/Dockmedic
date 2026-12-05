# infra-healer

An AI on-call agent for Docker containers. It watches a multi-container system, detects when a container fails, diagnoses which one and why, and brings it back.

Containers crash, freeze, run out of memory and take their neighbours down with them. Normally a person gets paged, opens a dashboard, works out which container is the real cause, and restarts or unpauses it. infra-healer is an attempt to hand that whole loop to an agent.

> **Status:** work in progress. The container system, monitoring and container chaos are done. The agent can observe the containers through Prometheus; giving it direct access to Docker so it can check container state and apply fixes is next.

---

## How it works

```
   ┌──────────────── Docker Compose ────────────────┐
   │                                                │
   │   api   worker   redis   postgres   loadgen    │ ◀── chaos: kill / pause
   │                                                │     a random container
   └──────────────────────┬─────────────────────────┘
                          │ metrics
                          ▼
                     prometheus ──▶ grafana
                          │
                          ▼
                 prometheus MCP server
                          │
                          ▼
                  agent (LangGraph)  ──▶  diagnosis
                          │
                          ▼  (next)
                   Docker MCP server  ──▶  restart / unpause
```

1. **Break**: Pumba kills or pauses one container at a time.
2. **Detect**: Prometheus shows the effect: a target goes down, the queue backs up, errors appear.
3. **Diagnose**: the agent queries the metrics and works out which container failed and what it caused downstream.
4. **Fix** *(next)*: the agent inspects container state and restarts or unpauses the container that failed.

## The containers

A small coffee-shop ordering service provides realistic traffic and realistic dependencies between containers, so one failure can cause others.

| Container | Role | Depends on |
|---|---|---|
| **api** | FastAPI app. Takes orders, writes them to Postgres, pushes the order ID onto a Redis queue. | postgres, redis |
| **worker** | Pulls order IDs off the queue and marks each order `processing` → `ready`. | postgres, redis |
| **loadgen** | Places random orders so there is always traffic. | api |
| **postgres** | Stores menu, orders and order items. | none |
| **redis** | Order queue between the API and the worker. | none |
| **pgadmin** | Web UI for the database. | postgres |

The api and worker containers have Docker health checks: the API checks Postgres and Redis through `/health`, and the worker writes a heartbeat to Redis that must be less than 30 seconds old.

## Container failures

[Pumba](https://github.com/alexei-led/pumba) is a chaos tool that acts on Docker containers. `scripts/chaos.py` picks one scenario every 5 minutes and logs it to `chaos.log`, which is the ground truth for checking the agent's diagnosis.

| Scenario | Container action | What it looks like | Fix |
|---|---|---|---|
| **Worker crash** | `kill` worker | Queue grows, orders processed drops to 0, worker target down | Restart worker |
| **Redis down** | `kill` redis | `redis_up` = 0, API errors, worker crashes too (cascade) | Restart redis, then worker |
| **Postgres freeze** | `pause` postgres | Almost silent in metrics; container is `paused` and health checks fail | Unpause postgres |

Monitoring containers (Prometheus, Grafana, `redis-exporter`) are labelled so Pumba never touches them; the agent needs them to see.

Planned scenarios: bad configuration, out of memory, database connection exhaustion.

## Monitoring

**Prometheus** scrapes the api, worker and `redis-exporter` containers every 15 seconds. **Grafana** comes with a provisioned **Infra** dashboard, and the agent reads the same signals:

| Panel | Query |
|---|---|
| Orders waiting in queue | `redis_key_size{key="orders"}` |
| Containers up | `up` |
| Redis up | `redis_up` |
| Orders processed per minute | `rate(orders_processed_total[1m]) * 60` |
| API errors per second | `sum(rate(http_requests_total{status="5xx"}[1m])) or vector(0)` |
| API response time (p95) | `histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket[1m])) by (le))` |

## The agent

`agent/agent.py` is a LangGraph agent built by hand:

```
START → model ──(asked for a tool?)── yes → tools ─┐
          ▲                                        │
          └────────────────────────────────────────┘
          │
          no → END
```

- **Tools** come from existing MCP servers rather than custom code. Today that is the [Prometheus MCP server](https://github.com/pab1it0/prometheus-mcp-server), run as a container over stdio; the agent writes its own PromQL. A Docker MCP server will add container state and actions (restart, unpause), limited to a safe allowlist.
- **Model** is accessed through [OpenRouter](https://openrouter.ai), so it can be swapped by changing one string.
- Runs on the host in a Python virtual environment, outside the containers it is watching.

---

## Getting started

### Prerequisites

- Docker Desktop
- Python 3.13
- An OpenRouter API key (for the agent)

### 1. Configure

```bash
cp .env.example .env
```

Fill in the values in `.env`.

### 2. Start the containers

```bash
docker compose up -d --build
```

| URL | Service |
|---|---|
| http://localhost:8000/docs | API docs |
| http://localhost:3000 | Grafana |
| http://localhost:9090 | Prometheus |
| http://localhost:5050 | pgAdmin |

### 3. Start chaos

```bash
python scripts/chaos.py
```

Stop it with `Ctrl+C`.

### 4. Run the agent

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate       # macOS / Linux
pip install -r agent/requirements.txt

python agent/agent.py
```

---

## Project structure

```
.
├── agent/                 LangGraph agent
├── backend/               api, worker and loadgen code
├── db/schema.sql          Database schema and menu data
├── grafana/provisioning/  Data source and Infra dashboard
├── prometheus/            Scrape config
├── scripts/chaos.py       Container chaos runner
├── docker-compose.yml
└── Dockerfile
```

## Roadmap

- [x] Multi-container system with health checks
- [x] Prometheus metrics and Grafana dashboard
- [x] Automated container chaos with Pumba
- [x] Agent reads container metrics through the Prometheus MCP server
- [ ] Runbook knowledge in the agent's prompt
- [ ] Docker MCP server: container state, logs, restart and unpause
- [ ] Agent fixes the failed container, then confirms recovery
- [ ] More failures: bad config, out of memory, database connection exhaustion
- [ ] Evaluate the agent's diagnosis and fix against `chaos.log`
