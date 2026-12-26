-- Chapter 95 schema. Idempotent: safe to run on every deploy (see app/db/migrate.py).
-- Schemas: control (repos, grants, revocations), data (indexes, graph, telemetry), audit (evidence).

CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA IF NOT EXISTS control;
CREATE SCHEMA IF NOT EXISTS data;
CREATE SCHEMA IF NOT EXISTS audit;

-- ---------- control plane ----------------------------------------------
CREATE TABLE IF NOT EXISTS control.repositories (
    repo_id       TEXT PRIMARY KEY,
    service_name  TEXT NOT NULL,
    display_name  TEXT NOT NULL,
    sensitivity   TEXT NOT NULL CHECK (sensitivity IN ('internal', 'restricted')),
    status        TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    acl_version   INT NOT NULL DEFAULT 1,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS control.repo_grants (
    repo_id     TEXT NOT NULL REFERENCES control.repositories(repo_id) ON DELETE CASCADE,
    subject_id  TEXT NOT NULL,
    granted_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (repo_id, subject_id)
);

CREATE TABLE IF NOT EXISTS control.revoked_subjects (
    subject_id  TEXT PRIMARY KEY,
    reason      TEXT NOT NULL,
    revoked_by  TEXT NOT NULL,
    revoked_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------- audit (append-only evidence) -------------------------------
CREATE TABLE IF NOT EXISTS audit.events (
    id                BIGSERIAL PRIMARY KEY,
    decision_id       TEXT,
    request_id        TEXT NOT NULL,
    subject_id        TEXT,
    tenant_id         TEXT,
    service_identity  TEXT NOT NULL,
    resource          TEXT NOT NULL,
    action            TEXT NOT NULL,
    decision          TEXT NOT NULL,
    policy_version    TEXT,
    reason_code       TEXT,
    question_sha256   TEXT,
    event_time        TIMESTAMPTZ NOT NULL DEFAULT now(),
    detail            JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE OR REPLACE FUNCTION audit.reject_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'audit events are append-only';
END;
$$;

DROP TRIGGER IF EXISTS audit_append_only ON audit.events;
CREATE TRIGGER audit_append_only
    BEFORE UPDATE OR DELETE ON audit.events
    FOR EACH ROW EXECUTE FUNCTION audit.reject_mutation();

-- ---------- data plane: index state and history ------------------------
CREATE TABLE IF NOT EXISTS data.repo_state (
    repo_id         TEXT PRIMARY KEY,
    indexed_commit  TEXT,
    index_version   TEXT NOT NULL DEFAULT 'none',
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- One row per (repo, commit, file). Keeps history so a diff between two commits is possible.
CREATE TABLE IF NOT EXISTS data.file_versions (
    repo_id               TEXT NOT NULL,
    commit_sha            TEXT NOT NULL,
    path                  TEXT NOT NULL,
    content_hash          TEXT NOT NULL,
    language              TEXT NOT NULL,
    parser                TEXT NOT NULL,
    parser_version        TEXT NOT NULL,
    coverage              TEXT NOT NULL CHECK (coverage IN ('full', 'partial', 'fallback', 'text', 'blocked', 'excluded')),
    extraction_confidence DOUBLE PRECISION NOT NULL,
    symbols               JSONB NOT NULL DEFAULT '[]'::jsonb,
    notes                 TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (repo_id, commit_sha, path)
);

-- Dimension 1536 = text-embedding-3-large with `dimensions=1536` (pgvector HNSW limit is 2000).
CREATE TABLE IF NOT EXISTS data.chunks (
    id                    BIGSERIAL PRIMARY KEY,
    repo_id               TEXT NOT NULL,
    commit_sha            TEXT NOT NULL,
    path                  TEXT NOT NULL,
    chunk_index           INT NOT NULL,
    modality              TEXT NOT NULL CHECK (modality IN ('code', 'api', 'doc', 'ci')),
    symbol                TEXT,
    symbol_kind           TEXT,
    language              TEXT NOT NULL,
    start_line            INT NOT NULL,
    end_line              INT NOT NULL,
    content_hash          TEXT NOT NULL,
    parser_version        TEXT NOT NULL,
    extraction_confidence DOUBLE PRECISION NOT NULL,
    content               TEXT NOT NULL,
    embedding             vector(1536) NOT NULL,
    embedding_model       TEXT NOT NULL,
    UNIQUE (repo_id, path, chunk_index)
);
CREATE INDEX IF NOT EXISTS chunks_scope_idx ON data.chunks (repo_id, modality);
CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw ON data.chunks USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS data.api_operations (
    repo_id          TEXT NOT NULL,
    commit_sha       TEXT NOT NULL,
    service          TEXT NOT NULL,
    spec_version     TEXT NOT NULL,
    method           TEXT NOT NULL,
    path             TEXT NOT NULL,
    operation_id     TEXT NOT NULL,
    summary          TEXT NOT NULL DEFAULT '',
    schema_ref       TEXT,
    request_required TEXT[] NOT NULL DEFAULT '{}',
    request_fields   TEXT[] NOT NULL DEFAULT '{}',
    response_codes   TEXT[] NOT NULL DEFAULT '{}',
    source_path      TEXT NOT NULL,
    PRIMARY KEY (repo_id, commit_sha, method, path)
);
CREATE INDEX IF NOT EXISTS api_spec_idx ON data.api_operations (service, spec_version);

-- Relationship graph. Edges are facts found in the code, the specs or the CI files.
CREATE TABLE IF NOT EXISTS data.graph_edges (
    repo_id     TEXT NOT NULL,
    commit_sha  TEXT NOT NULL,
    src         TEXT NOT NULL,
    relation    TEXT NOT NULL,
    dst         TEXT NOT NULL,
    PRIMARY KEY (repo_id, commit_sha, src, relation, dst)
);

CREATE TABLE IF NOT EXISTS data.deployments (
    deployment_id       TEXT PRIMARY KEY,
    repo_id             TEXT NOT NULL,
    service             TEXT NOT NULL,
    environment         TEXT NOT NULL,
    commit_sha          TEXT NOT NULL,
    previous_commit_sha TEXT,
    deployed_at         TIMESTAMPTZ NOT NULL,
    ci_run_id           TEXT NOT NULL,
    spec_version        TEXT NOT NULL
);

-- Telemetry evidence. Every row is time-bounded and tagged with service, environment and deployment.
CREATE TABLE IF NOT EXISTS data.telemetry_evidence (
    id                   BIGSERIAL PRIMARY KEY,
    trace_or_metric_ref  TEXT NOT NULL UNIQUE,
    service              TEXT NOT NULL,
    environment          TEXT NOT NULL,
    deployment_id        TEXT,
    time_start           TIMESTAMPTZ NOT NULL,
    time_end             TIMESTAMPTZ NOT NULL,
    signal_type          TEXT NOT NULL CHECK (signal_type IN ('trace', 'log', 'metric')),
    name                 TEXT NOT NULL,
    value                DOUBLE PRECISION,
    trace_id             TEXT,
    span_id              TEXT,
    correlation_id       TEXT,
    message              TEXT,
    attributes           JSONB NOT NULL DEFAULT '{}'::jsonb,
    sampling_metadata    JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS telemetry_scope_idx ON data.telemetry_evidence (service, environment, time_start);

CREATE TABLE IF NOT EXISTS data.secret_findings (
    id           BIGSERIAL PRIMARY KEY,
    repo_id      TEXT NOT NULL,
    commit_sha   TEXT NOT NULL,
    path         TEXT NOT NULL,
    rule         TEXT NOT NULL,
    line         INT NOT NULL,
    fingerprint  TEXT NOT NULL,
    action       TEXT NOT NULL CHECK (action IN ('redact', 'block')),
    found_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS data.ingestion_runs (
    id                BIGSERIAL PRIMARY KEY,
    repo_id           TEXT NOT NULL,
    mode              TEXT NOT NULL,
    from_commit       TEXT,
    to_commit         TEXT NOT NULL,
    files_seen        INT NOT NULL,
    files_changed     INT NOT NULL,
    files_unchanged   INT NOT NULL,
    files_deleted     INT NOT NULL,
    files_blocked     INT NOT NULL,
    chunks_written    INT NOT NULL,
    api_operations    INT NOT NULL,
    stale_references  INT NOT NULL,
    secret_findings   INT NOT NULL,
    started_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
