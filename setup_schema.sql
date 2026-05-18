-- ============================================================
-- PostgreSQL Schema: "Just Use Postgres" stack
-- One database to replace them all
-- ============================================================

-- 01 ─ Document DB (MongoDB replacement)
CREATE TABLE IF NOT EXISTS documents (
    id          BIGSERIAL PRIMARY KEY,
    doc         JSONB NOT NULL,
    created_at  TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_documents_gin ON documents USING GIN (doc);
CREATE INDEX IF NOT EXISTS idx_documents_metadata_country ON documents ((doc->'metadata'->>'country'));

-- 02 ─ Job Queue (Redis/RabbitMQ replacement)
CREATE TABLE IF NOT EXISTS job_queue (
    id          BIGSERIAL PRIMARY KEY,
    payload     JSONB NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending',  -- pending | processing | done
    created_at  TIMESTAMPTZ DEFAULT now(),
    started_at  TIMESTAMPTZ,
    finished_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_job_queue_status ON job_queue (status, created_at);

-- 03 ─ Full-text Search (Elasticsearch replacement)
CREATE TABLE IF NOT EXISTS articles (
    id          BIGSERIAL PRIMARY KEY,
    title       TEXT NOT NULL,
    body        TEXT NOT NULL,
    search_vec  TSVECTOR GENERATED ALWAYS AS (
        setweight(to_tsvector('english', coalesce(title, '')), 'A') ||
        setweight(to_tsvector('english', coalesce(body,  '')), 'B')
    ) STORED,
    created_at  TIMESTAMPTZ DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_articles_search ON articles USING GIN (search_vec);
-- pg_trgm index for fuzzy / typo-tolerant matching
CREATE INDEX IF NOT EXISTS idx_articles_title_trgm ON articles USING GIN (title gin_trgm_ops);

-- 04 ─ Vector Search (Pinecone replacement)
CREATE TABLE IF NOT EXISTS embeddings (
    id          BIGSERIAL PRIMARY KEY,
    text        TEXT NOT NULL,
    embedding   vector(384) NOT NULL,
    metadata    JSONB,
    created_at  TIMESTAMPTZ DEFAULT now()
);
-- IVFFlat for larger datasets, HNSW for fast approximate search
CREATE INDEX IF NOT EXISTS idx_embeddings_hnsw ON embeddings USING hnsw (embedding vector_cosine_ops);

-- 05 ─ GIS / Spatial (PostGIS alternative — native lat/lon)
CREATE TABLE IF NOT EXISTS locations (
    id          BIGSERIAL PRIMARY KEY,
    name        TEXT NOT NULL,
    lat         DOUBLE PRECISION NOT NULL,
    lon         DOUBLE PRECISION NOT NULL,
    point       POINT GENERATED ALWAYS AS (point(lon, lat)) STORED
);
CREATE INDEX IF NOT EXISTS idx_locations_point ON locations USING GIST (point);

-- 06 ─ Time-series (InfluxDB replacement)
CREATE TABLE IF NOT EXISTS events (
    id          BIGSERIAL,
    ts          TIMESTAMPTZ NOT NULL DEFAULT now(),
    device_id   TEXT NOT NULL,
    metric      TEXT NOT NULL,
    value       DOUBLE PRECISION NOT NULL
) PARTITION BY RANGE (ts);

-- Create partitions for 2025-2026 by month (extensible)
DO $$
DECLARE
    y int; m int;
BEGIN
    FOR y IN 2025..2026 LOOP
        FOR m IN 1..12 LOOP
            EXECUTE format(
                'CREATE TABLE IF NOT EXISTS events_%s_%s PARTITION OF events
                 FOR VALUES FROM (%L) TO (%L)',
                y, to_char(m, 'FM00'),
                format('%s-%s-01', y, to_char(m, 'FM00'))::date,
                (format('%s-%s-01', y, to_char(m, 'FM00'))::date + interval '1 month')::date
            );
        END LOOP;
    END LOOP;
END $$;

CREATE INDEX IF NOT EXISTS idx_events_ts ON events USING BRIN (ts);
CREATE INDEX IF NOT EXISTS idx_events_device ON events (device_id, ts);

-- 07 ─ Analytics (Snowflake replacement — materialized views)
CREATE TABLE IF NOT EXISTS sales (
    id          BIGSERIAL PRIMARY KEY,
    product     TEXT NOT NULL,
    category    TEXT NOT NULL,
    amount      NUMERIC(12,2) NOT NULL,
    quantity    INT NOT NULL,
    sold_at     TIMESTAMPTZ DEFAULT now()
);

CREATE MATERIALIZED VIEW IF NOT EXISTS mv_sales_hourly AS
SELECT
    date_trunc('hour', sold_at) AS hour,
    product,
    category,
    sum(amount)   AS total_revenue,
    sum(quantity) AS total_units,
    count(*)      AS order_count
FROM sales
GROUP BY 1, 2, 3;

CREATE UNIQUE INDEX IF NOT EXISTS idx_mv_sales_hourly
    ON mv_sales_hourly (hour, product, category);

-- 08 ─ API (Express/Fastify replacement — row-level security)
CREATE TABLE IF NOT EXISTS api_users (
    id          BIGSERIAL PRIMARY KEY,
    username    TEXT NOT NULL UNIQUE,
    api_token   TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS api_items (
    id          BIGSERIAL PRIMARY KEY,
    owner_id    BIGINT NOT NULL REFERENCES api_users(id),
    title       TEXT NOT NULL,
    body        TEXT,
    created_at  TIMESTAMPTZ DEFAULT now()
);

ALTER TABLE api_items ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS api_items_owner_policy ON api_items;
CREATE POLICY api_items_owner_policy ON api_items
    USING (owner_id = current_setting('app.current_user_id')::bigint)
    WITH CHECK (owner_id = current_setting('app.current_user_id')::bigint);

-- 09 ─ In-Memory Cache (Redis replacement — UNLOGGED table)
CREATE UNLOGGED TABLE IF NOT EXISTS cache_unlogged (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- 10 ─ Auth (bcrypt replacement — pgcrypto)
CREATE EXTENSION IF NOT EXISTS pgcrypto;
