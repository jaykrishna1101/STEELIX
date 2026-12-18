-- Proposed (unapplied) schema for A02 Citizen Knowledge RAG.
-- Requires migration-steward review and deployment. Do not apply automatically.

CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.support_knowledge_documents (
    doc_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    source_type TEXT NOT NULL CHECK (source_type IN (
        'user_guide', 'faq', 'navigation', 'policy', 'accessibility',
        'department_catalogue', 'category_catalogue', 'public_procedure', 'public_contact'
    )),
    authority_rank INTEGER NOT NULL DEFAULT 50,
    jurisdiction_scope TEXT NOT NULL DEFAULT 'nanded_municipal',
    locale TEXT NOT NULL DEFAULT 'en',
    version TEXT NOT NULL DEFAULT '1.0',
    content_sha256 TEXT NOT NULL,
    is_approved BOOLEAN NOT NULL DEFAULT FALSE,
    is_obsolete BOOLEAN NOT NULL DEFAULT FALSE,
    effective_from TIMESTAMPTZ NULL,
    effective_to TIMESTAMPTZ NULL,
    source_uri TEXT NOT NULL DEFAULT '',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS app.support_knowledge_chunks (
    chunk_id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL REFERENCES app.support_knowledge_documents(doc_id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
    content TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    model_name TEXT NULL,
    model_version TEXT NULL,
    dimensions INTEGER NULL,
    embedding vector NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (doc_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_support_knowledge_chunks_model
    ON app.support_knowledge_chunks (model_name, model_version, dimensions);
