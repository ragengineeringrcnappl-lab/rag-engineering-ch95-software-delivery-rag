# Chapter 95: RAG for Software Delivery (code, APIs, runtime telemetry)

A question-answering system for software delivery teams. It indexes code, OpenAPI contracts,
CI workflows, runbooks and production 5xx telemetry for a set of repositories, then answers
questions such as "why does POST /v1/orders return 5xx since the 7c0e9b4 deploy?" with
labelled claims (`verified`, `hypothesis`, `missing`) and citations that resolve.

All data in this project is **synthetic**. The repositories, deployments, identities, telemetry and
secret-looking values are invented fixtures under `backend/data/fixtures/` and are labelled as such.

## Screenshots

| | |
|---|---|
| ![Ask the assistant: incident question with verified, hypothesis and missing claims](docs/screenshots/01-ask-incident.png) | ![Knowledge Base: About this Project with architecture](docs/screenshots/02-kb-about-architecture.png) |
| ![Repositories and indexing](docs/screenshots/03-repositories-indexing.png) | ![Access and policy](docs/screenshots/04-access-policy.png) |
| ![API reference](docs/screenshots/05-api-reference.png) | ![Check My Understanding](docs/screenshots/06-check-my-understanding.png) |

Regenerate them with `python3 scripts/take_screenshots.py` while the stack is up.

## Run it

Requirements: Docker with Compose v2. Nothing is installed on the host Python or Node.

```bash
cp .env.example .env          # optional; defaults work for local demo
docker compose up --build
```

Services and host ports (chosen to avoid other local stacks):

| Service | URL |
|---|---|
| UI | http://localhost:8204 |
| Control plane (auth, policy, audit) Swagger | http://localhost:8108/docs |
| Data plane (indexing, query, evidence) Swagger | http://localhost:8109/docs |
| PostgreSQL 17 + pgvector | localhost:5444 |

On first start the `migrate` job applies `backend/app/db/schema.sql` and the data plane indexes the
fixture repositories (`INDEX_ON_START=true`). Stop with `docker compose down` (keeps the volume) or
`docker compose down -v` (drops indexed data).

Demo sign-in: pick an identity in the top bar. `ic-rivera` (incident commander) can ask production
questions; `dev-ana` (developer, staging only) is denied production questions with
`ENVIRONMENT_NOT_ENTITLED`; `ext-partner` belongs to a tenant that is not enabled.

## Tests

Unit tests run without a database or network:

```bash
docker compose --profile test run --rm tests          # runs inside the backend image
# or locally, in a virtualenv kept outside the project folder:
python3 -m venv ~/venvs/ch95 && ~/venvs/ch95/bin/pip install -r backend/requirements.txt
cd backend && ~/venvs/ch95/bin/python -m pytest -q
```

Last local run: **108 passed, 20 skipped** (the skipped tests are the live tests).

Live tests call the running stack (control and data plane on 8108/8109) and are skipped unless
`LIVE_STACK=1`:

```bash
docker compose up -d postgres migrate control-plane data-plane
cd backend && LIVE_STACK=1 ~/venvs/ch95/bin/python -m pytest -q -m live
```

Last live run: **20 passed**.

## Evaluation

`python3 scripts/run_eval.py --repeat 3` runs the 18 fixture queries against the live stack and
writes `docs/evaluation/eval-results.json`. Measured numbers and limits are in
`docs/evaluation/eval-report.md`. Headline: evidence recall@5 1.0, version alignment 1.0,
denial accuracy 1.0, zero secret and excluded-path leaks; groundedness 0.982 (not yet traced);
the text-only baseline gets code recall@5 1.0 but cannot support version alignment (0.0).

## API

All endpoints are documented in Swagger (links above) and in the UI under **API reference**.

Control plane (`:8108`):

- `GET /health`; `POST /v1/auth/login`
- `GET /v1/repos`; `POST /v1/repos/{repo_id}/archive`; `POST /v1/repos/{repo_id}/restore`
- `POST /v1/repos/{repo_id}/grants`; `DELETE /v1/repos/{repo_id}/grants/{subject_id}`
- `POST /v1/subjects/{subject_id}/revoke`; `DELETE /v1/subjects/{subject_id}/revoke`
- `GET /v1/access/policy`; `GET /v1/access/matrix`
- `POST /v1/decisions` (service-to-service, requires `X-Service-Secret`)
- `GET /v1/audit/events` (auditor roles)

Data plane (`:8109`):

- `GET /health`; `GET /v1/status`
- `POST /v1/query` (200 answer, 403 denial with reason code, 401 bad token)
- `GET /v1/index/status`; `GET /v1/index/runs`
- `POST /v1/repos/{repo_id}/index` and `DELETE /v1/repos/{repo_id}/index` (platform admin)
- `GET /v1/secret-findings` (auditor roles; values are never returned)
- `GET /v1/deployments`; `GET /v1/telemetry/series`; `GET /v1/contracts/diff`
- `POST /v1/telemetry/import` (platform admin)

## Knowledge Base in the UI

The left menu has a **Knowledge Base** group:

- **About this Project**: architecture diagram, goals, personas, acceptance criteria with test evidence.
- **Term Glossary**: searchable terms used in the code and the UI.
- **Tools & Frameworks**: each tool, what it does here, and where it lives in the code.
- **Explain the Code**: one question followed from the browser to the audit trail, with file references.

**Check My Understanding** is the last item in the left menu. It has quizzes for each of the four
Knowledge Base topics (8, 8, 7 and 8 questions).

## Layout

```
backend/app/agents/      one file per agent (parsers, ingestion, router, policy, retrieval, graph, alignment, answer, verifier, audit)
backend/app/workflows/   LangGraph question workflow
backend/app/ingestion/   chunking (LangChain splitter), incremental diff, connector for fixtures
backend/app/control_plane/ and backend/app/data_plane/   the two FastAPI services
backend/app/db/schema.sql PostgreSQL 17 + pgvector schema, append-only audit trigger
frontend/                React + Vite UI, served by nginx (proxies /api/control and /api/data)
deploy/azure/main.bicep  Azure sketch (NOT validated, see limitations)
docs/adr/                ADR-001
docs/evaluation/         eval report and results
scripts/                 run_eval.py, take_screenshots.py
```

## Limitations

- Synthetic data only. The repositories, deployments and telemetry are fabricated for teaching.
- Not deployed to Azure. `deploy/azure/main.bicep` was written but **not validated**: the Azure CLI is
  not installed here, so `az bicep build` and `what-if` were not run.
- Azure OpenAI paths (`FF_AZURE_EMBEDDINGS_ENABLED`, `FF_AZURE_CHAT_ENABLED`) were not exercised. Default
  embeddings are an offline hashing embedder: lexical overlap, not semantic similarity, so paraphrased
  questions can miss evidence.
- Go and other non-Python code is indexed as 40-line windows with `coverage: fallback`; symbols and
  call edges are not extracted for them.
- Reachability is name-based over the call graph, so it can over-approximate (for example a common name
  shared by two functions).
- Alignment is a lower bound: production traces are sampled at 10%, and a missing trace is reported as
  missing evidence, not as absence of a code path.
- The groundedness score (0.982) has one or more uncited labelled claims that were not traced.
- Demo identities and HMAC keys are for local use. The control plane refuses to start in production mode
  with the development secrets.
- No decision cache, by design: a revoked grant must apply to the next question. This costs one control
  plane call per question.
- The eval is 18 hand-written queries on one small corpus. Numbers will not transfer to other corpora.
