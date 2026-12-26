// Knowledge Base content: about, glossary, tools and frameworks, code walkthrough, and quizzes.
// Every fact here is about this synthetic project. Repositories, APIs and telemetry are fixtures.

export const ABOUT = {
  title: "Software Delivery Engineering Intelligence",
  summary:
    "An engineering assistant for one microservice. It answers from source code, OpenAPI specs, ADRs, CI workflows, runbooks and telemetry, and it says which parts of an answer are verified, which are hypotheses and which evidence is missing. Based on Chapter 95 of Complete RAG Engineering (multimodal structure and evidence alignment).",
  goals: [
    "Keep code, API, CI and runtime evidence structured instead of flattening everything to text.",
    "Align a runtime symptom with the deployment window, the changed code and the traces that name it.",
    "Cite the commit SHA, file and line range, spec version or telemetry time window for every claim.",
    "Never present correlation as a proven cause. Only a trace or log that names the changed code validates it.",
  ],
  personas: [
    ["Developer", "Asks where code lives and how a handler works. Sees staging telemetry only."],
    ["SRE", "Reads staging and production telemetry and the deployment history."],
    ["API owner", "Asks which spec version says what, and what changed between versions."],
    ["Incident commander", "Aligns a 5xx spike with deployments, code and traces in production."],
    ["Security engineer", "Reviews access decisions, secret findings and the audit trail. No telemetry."],
    ["Engineering manager", "Reads documents and decisions only. No repository access."],
  ],
  architecture: [
    "Connectors read synthetic repositories, OpenAPI files, CI files, deployments and telemetry.",
    "Parsers: Python AST for symbols and routes, OpenAPI YAML, CI YAML, Markdown headings, fallback windows.",
    "Secret scanning runs before parsing and before telemetry is stored. Private-key files are blocked.",
    "Typed store in PostgreSQL 17 with pgvector: file history, chunks, API operations, graph edges, telemetry.",
    "Control plane (FastAPI, :8108): identity, grants, revocation, signed decisions, audit reads.",
    "Data plane (FastAPI, :8109): LangGraph workflow over the agents, indexing, evidence endpoints.",
    "Frontend (React, nginx on :8204) with the Swagger links and this Knowledge Base.",
  ],
  acceptance: [
    ["Citations", "A code citation resolves to the commit and line range that hold the symbol.", "eval: citation correctness; live test"],
    ["Version", "A v2 question is answered only from spec 2.0.0.", "live test: v2 pin; eval: version alignment"],
    ["Time window", "Telemetry is environment-specific and time-bounded.", "unit test: scope; live test: developer denied"],
    ["Extraction", "Missing parser coverage is disclosed as extraction uncertainty.", "live test: Go worker fallback"],
    ["Cross-repo", "A repository without a grant is excluded, and a named one is denied.", "live test: payments denied"],
    ["Secrets", "A planted secret never appears in an answer, a finding value or a log.", "live test; unit tests on the scanner"],
    ["Hypothesis", "A correlation without a validating trace is labelled hypothesis.", "unit test: alignment; eval: calibration"],
    ["Incremental", "Changed files re-index without stale symbol references.", "live test: stale chunks = 0"],
  ],
};

export const GLOSSARY = [
  ["CodeChunk", "A piece of source with repo, commit SHA, path, symbol, language, line range, content hash and parser version."],
  ["ApiOperation", "One OpenAPI operation: spec version, method, path, operation id, request schema and response codes."],
  ["TelemetryEvidence", "A trace, log or metric point with service, environment, deployment id, time window and sampling metadata."],
  ["Verified", "A claim shown directly by cited evidence: a metric shift, a trace that names the code, a contract change."],
  ["Hypothesis", "A candidate explanation that is time-aligned or code-adjacent but not validated. It carries a capped confidence."],
  ["Missing evidence", "Evidence the question needed and the caller could not get: out of scope, not sampled, not indexed."],
  ["Validated link", "A failing trace or log of the same deployment that names a changed function and its file."],
  ["Alignment", "Joining a symptom to a deployment window, the commits deployed in it and the code they changed."],
  ["Reachable", "A function that a route handler can call, found by name through the call graph. An over-approximation."],
  ["Incremental indexing", "Re-indexing only files whose content hash changed since the last indexed commit."],
  ["Stale reference", "A chunk that points at an old commit or at a file that no longer exists. The index must have none."],
  ["Structure-aware indexing", "Chunks follow code structure (symbols, operations, jobs, headings) and keep exact line ranges."],
  ["Text-only baseline", "The comparison index: every file cut into fixed windows, with no symbols, versions or access control."],
  ["Signed decision", "A control-plane decision with a scope, an expiry and an HMAC. The data plane verifies it before retrieving."],
  ["Scope", "The repositories, evidence kinds and environments one request may use. Computed per request, never cached."],
  ["Secret scanning", "Rules that block private-key files and redact credential values before indexing or storing telemetry."],
  ["Fingerprint", "A short SHA-256 of a secret value, stored in findings so the value itself is never kept."],
  ["Sampling metadata", "The sample rate on a trace. A missing trace under 10 percent sampling is weak evidence."],
  ["Spec version", "The info.version of an OpenAPI document. Answers can be pinned to a major version."],
  ["Breaking change", "A contract change that makes an existing client fail, such as a newly required request field."],
  ["Append-only audit", "An evidence log the database refuses to update or delete. Questions are stored as hashes."],
  ["Demo identity", "A synthetic user with roles and grants, used to show access. Production uses OIDC."],
];

export const TOOLS = [
  { group: "Backend and API", items: [
    ["Python 3.12", "Runtime for both services and the tests.", "backend/Dockerfile"],
    ["FastAPI and Pydantic v2", "Typed HTTP APIs, request validation and generated OpenAPI with summaries, tags and responses.", "backend/app/control_plane/api.py, backend/app/data_plane/api.py, backend/app/models.py"],
    ["Uvicorn", "ASGI server for both services.", "docker-compose.yml (control-plane, data-plane)"],
    ["httpx", "Async client from the data plane to the control plane.", "backend/app/data_plane/control_client.py"],
  ]},
  { group: "Orchestration and LLM stack", items: [
    ["LangGraph", "Runs the question path as a graph with a short-circuit to audit on any denial.", "backend/app/workflows/query_graph.py"],
    ["LangChain core", "Embeddings interface shared by the offline hashing embedder and Azure.", "backend/app/llm/embeddings.py"],
    ["LangChain text splitters", "Recursive character splitting with start offsets, converted to exact line ranges.", "backend/app/ingestion/chunking.py"],
    ["LangChain OpenAI", "AzureOpenAIEmbeddings (text-embedding-3-large, 1536 dims) and AzureChatOpenAI, behind feature flags.", "backend/app/llm/embeddings.py, backend/app/llm/answerer.py"],
  ]},
  { group: "Parsing and ingestion", items: [
    ["Python ast (stdlib)", "Symbols, line ranges, route decorators and call names for Python source.", "backend/app/agents/parser_python_agent.py"],
    ["PyYAML", "OpenAPI and GitHub Actions YAML.", "backend/app/agents/parser_openapi_agent.py, parser_ci_agent.py"],
    ["Markdown headings", "ADR and runbook sections keep their titles.", "backend/app/agents/parser_markdown_agent.py"],
    ["Secret scanner (regex rules)", "Blocks private keys, redacts credential assignments and bearer tokens.", "backend/app/security/secret_scanner.py"],
  ]},
  { group: "Data", items: [
    ["PostgreSQL 17", "Control, data and audit schemas in one database.", "docker-compose.yml (postgres), backend/app/db/schema.sql"],
    ["pgvector", "vector(1536) column with an HNSW cosine index for chunk retrieval.", "backend/app/db/schema.sql, backend/app/data_plane/retrieval.py"],
    ["psycopg 3 and psycopg-pool", "Database driver and connection pools.", "backend/app/data_plane/api.py, backend/app/db/migrate.py"],
  ]},
  { group: "Security", items: [
    ["HMAC-SHA256 tokens", "Demo identity tokens with expiry and a unique id.", "backend/app/security/tokens.py"],
    ["Signed decisions", "Scope signed by the control plane and verified by the data plane, bound to the subject.", "backend/app/security/envelope.py"],
    ["Append-only audit trigger", "A database trigger rejects UPDATE and DELETE on audit events.", "backend/app/db/schema.sql"],
  ]},
  { group: "Frontend and delivery", items: [
    ["React 18 and Vite", "The workspace and the Knowledge Base. Plain CSS and inline SVG, no chart library.", "frontend/src"],
    ["nginx", "Serves the build and proxies /api/control and /api/data.", "frontend/nginx.conf"],
    ["Docker Compose", "One command starts the stack. A test profile runs the suite.", "docker-compose.yml"],
    ["Azure Container Apps, PostgreSQL Flexible Server, Azure OpenAI", "Target deployment, described in Bicep and not validated here.", "deploy/azure/main.bicep"],
    ["Playwright (screenshots only)", "Captures the UI for the README.", "scripts/take_screenshots.py"],
  ]},
];

export const CODE_GUIDE = [
  { title: "1. The browser asks a question", file: "frontend/src/pages/Ask.jsx", text: "The Ask page posts the question with the bearer token to the data plane through nginx at /api/data/v1/query." },
  { title: "2. Identity", file: "backend/app/agents/identity_agent.py", text: "The token is verified with the identity secret. A bad token ends the request with 401 and is still audited." },
  { title: "3. Route", file: "backend/app/agents/query_router_agent.py", text: "Pure keyword router. It picks code, api, doc, ci or telemetry, flags incidents, reads the named operation, version pin, environment and repositories." },
  { title: "4. Signed decision", file: "backend/app/agents/policy_agent.py", text: "The data plane asks the control plane for a decision and verifies the envelope: signature, key id, expiry and subject." },
  { title: "5. Scope", file: "backend/app/agents/enforcement_agent.py", text: "compute_scope intersects the question with the decision: granted repositories, allowed signals, allowed environments. Denials carry a reason code." },
  { title: "6. Retrieval", file: "backend/app/data_plane/retrieval.py", text: "Chunks use pgvector cosine and lexical overlap fused by reciprocal rank. Telemetry and API operations are exact, filtered lookups." },
  { title: "7. Graph and alignment", file: "backend/app/agents/alignment_agent.py", text: "Finds the deployment before the spike, the changed functions reachable from the handler and the traces that name them. Only a validating trace makes a claim verified." },
  { title: "8. Answer", file: "backend/app/agents/answer_agent.py", text: "Builds claims from templates over cited rows. The optional chat model may rewrite the summary only." },
  { title: "9. Citation verifier", file: "backend/app/agents/citation_verifier_agent.py", text: "Checks each citation in the database. A verified claim without a resolvable source is downgraded to missing evidence." },
  { title: "10. Audit", file: "backend/app/agents/audit_agent.py", text: "One row per request, allowed or denied, with the question as a SHA-256 hash. The table refuses updates." },
  { title: "11. Indexing behind it", file: "backend/app/agents/ingestion_agent.py", text: "Connectors, path rules, secret scan, parser agents, embeddings, then the typed store. Incremental runs re-stamp unchanged files and check for stale references." },
];

export const QUIZZES = {
  about: {
    title: "About this Project",
    questions: [
      { question: "Which kind of evidence does the assistant keep structured rather than flattening to text?", options: ["Only PDFs", "Code symbols, API operations, CI jobs and telemetry rows", "Only chat logs", "Images"], answer: 1, explain: "Code, APIs, CI and telemetry each keep their own structure so citations can point to exact lines, versions and time windows." },
      { question: "When is a correlation between a deployment and a 5xx spike labelled verified?", options: ["Whenever they happen in the same hour", "When a failing trace of that deployment names a changed function and its file", "When the deploy is the newest one", "When the model says so"], answer: 1, explain: "Only a validating trace or log that names the changed code makes the link verified. Timing alone stays a hypothesis." },
      { question: "What does the control plane sign?", options: ["The answer text", "The caller's scope: repositories, signals and environments", "The embeddings", "The Swagger page"], answer: 1, explain: "The signed decision is the scope. The data plane verifies it before any retrieval." },
      { question: "Why is there no decision cache in this project?", options: ["Caches are not allowed", "A revoked grant must take effect on the next question", "Caches are too slow for Docker", "Decisions never change"], answer: 1, explain: "Fresh decisions make revocation immediate. The trade-off is a control-plane call per question." },
      { question: "Which deployment does the alignment pick for a spike?", options: ["The first one ever", "The latest deployment of that service and environment before the spike, within the lookback", "Any deployment", "The one in the README"], answer: 1, explain: "The latest deployment before the spike within the lookback window is the candidate. Others become hypotheses or are ignored." },
      { question: "What happens to a question about production when the caller only has staging?", options: ["Production data is shown anyway", "The request is denied with ENVIRONMENT_NOT_ENTITLED when production is named", "The answer is cached", "The question is rewritten"], answer: 1, explain: "A named environment outside the role's scope is denied. An unnamed one falls back to staging and says so." },
      { question: "What must the assistant say when a file is parsed as plain windows?", options: ["Nothing", "That extraction coverage is fallback and the symbols are unknown", "That the file is perfect", "That the file is empty"], answer: 1, explain: "Missing parser coverage is disclosed as extraction uncertainty, with its confidence." },
      { question: "Which repositories does this project index by default?", options: ["Everything, including vendor code", "Only paths that are not vendored or generated, unless configured", "Only the README", "Only binaries"], answer: 1, explain: "Vendor, generated and dependency paths are excluded unless INDEX_GENERATED_AND_VENDOR is set." },
    ],
  },
  glossary: {
    title: "Term Glossary",
    questions: [
      { question: "What does 'reachable' mean in this project?", options: ["Reachable over the network", "A function a route handler can call, found by call name", "A test that passes", "A file that exists"], answer: 1, explain: "Reachability follows calls by name. It over-approximates, so the answer labels it a candidate." },
      { question: "What is a sampling rate of 0.1 used for?", options: ["Speed", "Reminding that a missing trace is weak evidence", "Encryption", "Retention"], answer: 1, explain: "Only 10 percent of requests produce a trace, so absence of a trace does not prove absence of a code path." },
      { question: "What is a fingerprint in the secret findings?", options: ["The secret itself", "A short hash of the value, so the value is never stored", "A user id", "A commit SHA"], answer: 1, explain: "The finding stores a SHA-256 prefix. The value is never kept or returned." },
      { question: "What is a stale reference?", options: ["An old password", "A chunk that points at an old commit or a file that no longer exists", "A cached page", "A log level"], answer: 1, explain: "The index must contain none. The ingestion run reports the count after each run." },
      { question: "Which label means 'shown directly by cited evidence'?", options: ["hypothesis", "missing", "verified", "stale"], answer: 2, explain: "Verified claims always cite a resolvable source." },
      { question: "What is a spec version used for in a question?", options: ["Font size", "Pinning an answer to one OpenAPI major version", "Choosing a colour", "Setting a timeout"], answer: 1, explain: "A pinned question is answered only from operations of that major version." },
      { question: "What is an ApiOperation?", options: ["A database index", "One OpenAPI operation with method, path, operation id and schema", "A deployment", "A log line"], answer: 1, explain: "ApiOperation rows are parsed from the OpenAPI document of one commit." },
      { question: "What does an append-only audit mean here?", options: ["Rows can be edited by admins", "The database refuses UPDATE and DELETE on audit events", "Rows are deleted nightly", "Rows are kept only in memory"], answer: 1, explain: "A trigger rejects mutations, and questions are stored only as hashes." },
    ],
  },
  tools: {
    title: "Tools & Frameworks",
    questions: [
      { question: "Which framework runs the question path as a graph?", options: ["Celery", "LangGraph", "Airflow", "Kafka"], answer: 1, explain: "LangGraph runs identity, route, policy, scope, retrieval, alignment, answer, verification and audit as nodes." },
      { question: "Which PostgreSQL extension stores the embeddings?", options: ["pg_cron", "pgvector", "PostGIS", "hstore"], answer: 1, explain: "pgvector stores vector(1536) columns with an HNSW index." },
      { question: "Which library splits text while keeping start offsets?", options: ["requests", "LangChain text splitters", "pandas", "numpy"], answer: 1, explain: "The recursive splitter with add_start_index gives the offset, converted to lines." },
      { question: "Which standard-library module parses Python symbols?", options: ["re", "ast", "csv", "zipfile"], answer: 1, explain: "The ast module gives function, class and method ranges and call names." },
      { question: "Which web server serves the React build and proxies the APIs?", options: ["Apache", "nginx", "IIS", "Caddy"], answer: 1, explain: "nginx serves the build and proxies /api/control and /api/data." },
      { question: "Why is there no chart library in the UI?", options: ["Charts are forbidden", "The 5xx series and the architecture are plain inline SVG", "React cannot draw", "Charts need a database"], answer: 1, explain: "The series and diagram are small SVG components, which keeps the bundle light." },
      { question: "Which Azure service is the target for embeddings in the Bicep file?", options: ["Azure Blob Storage", "Azure OpenAI with text-embedding-3-large", "Azure Maps", "Azure DevOps"], answer: 1, explain: "The deployment declares text-embedding-3-large with 1536 dimensions. The Bicep is not validated here." },
    ],
  },
  code: {
    title: "Explain the Code",
    questions: [
      { question: "Which file verifies the bearer token?", options: ["policy_agent.py", "identity_agent.py", "audit_agent.py", "retrieval.py"], answer: 1, explain: "identity_agent.py verifies the token and nothing else trusts the request body for identity." },
      { question: "What does the policy agent do with the envelope before trusting it?", options: ["Nothing", "Verifies the signature, key id, expiry and subject binding", "Translates it to JSON", "Sends it to the browser"], answer: 1, explain: "An unverifiable decision is treated as a denial." },
      { question: "Which agent turns a question and a decision into the allowed scope?", options: ["query_router_agent", "enforcement_agent", "answer_agent", "graph_agent"], answer: 1, explain: "compute_scope in enforcement_agent intersects the question with the signed decision." },
      { question: "Where is the 5xx alignment logic?", options: ["alignment_agent.py", "parser_ci_agent.py", "secret_scanner.py", "schema.sql"], answer: 0, explain: "align() in alignment_agent.py is a pure function, so it is unit tested without a database." },
      { question: "What does the citation verifier check?", options: ["The spelling of the answer", "That each citation resolves in the database and stays in scope", "The colour of the UI", "The Swagger version"], answer: 1, explain: "Unresolved verified claims are downgraded to missing evidence." },
      { question: "Which step is skipped for a denied request?", options: ["Audit", "Retrieval and answer", "Identity", "Policy request"], answer: 1, explain: "The graph jumps to audit on any denial, so retrieval never runs for a denied request." },
      { question: "Where do incremental re-index decisions come from?", options: ["A random number", "plan_incremental, which compares content hashes of two commits", "The UI", "The README"], answer: 1, explain: "plan_incremental is pure. Unchanged files are re-stamped, changed files re-parsed, deleted files removed." },
      { question: "Why are telemetry rows redacted before they are stored?", options: ["For speed", "So a planted credential in a log never reaches the database", "Because of the UI", "It is not redacted"], answer: 1, explain: "Redaction runs in the telemetry parser before the insert, so the value is never stored." },
    ],
  },
};
