-- Phase 2: Durable Department AI Conversations, Pinned Runs, Checkpoints, and Scoped Activity

CREATE TABLE IF NOT EXISTS app.department_ai_threads (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE RESTRICT,
    department_agent_id uuid NOT NULL REFERENCES app.department_agents(id) ON DELETE RESTRICT,
    owner_user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    grievance_id uuid NULL REFERENCES app.grievances(id) ON DELETE SET NULL,
    title text NOT NULL DEFAULT 'Department AI Session'
        CHECK (length(trim(title)) BETWEEN 1 AND 200 AND title !~ E'[\\r\\n]'),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS app.department_ai_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    thread_id uuid NOT NULL REFERENCES app.department_ai_threads(id) ON DELETE CASCADE,
    department_id uuid NOT NULL REFERENCES app.departments(id) ON DELETE RESTRICT,
    department_agent_id uuid NOT NULL REFERENCES app.department_agents(id) ON DELETE RESTRICT,
    published_revision_id uuid NOT NULL REFERENCES app.department_agent_revisions(id) ON DELETE RESTRICT,
    published_revision_number integer NOT NULL CHECK (published_revision_number >= 1),
    workflow_run_id uuid NOT NULL REFERENCES app.workflow_runs(id) ON DELETE CASCADE,
    workflow_job_id uuid NULL REFERENCES app.workflow_jobs(id) ON DELETE SET NULL,
    correlation_id uuid NOT NULL,
    actor_user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    idempotency_key text NULL,
    status text NOT NULL DEFAULT 'queued' CHECK (
        status IN (
            'queued',
            'running',
            'interrupted',
            'waiting_for_input',
            'completed',
            'failed',
            'cancelled'
        )
    ),
    model_provider text NOT NULL,
    model_name text NOT NULL,
    steps_used integer NOT NULL DEFAULT 0 CHECK (steps_used >= 0),
    tool_calls_used integer NOT NULL DEFAULT 0 CHECK (tool_calls_used >= 0),
    elapsed_active_ms integer NOT NULL DEFAULT 0 CHECK (elapsed_active_ms >= 0),
    resumable boolean NOT NULL DEFAULT false,
    duration_ms integer NULL CHECK (duration_ms IS NULL OR duration_ms >= 0),
    error_code text NULL CHECK (error_code IS NULL OR length(error_code) <= 80),
    error_detail text NULL CHECK (error_detail IS NULL OR length(error_detail) <= 1000),
    checkpoint_state jsonb NOT NULL DEFAULT '{}'::jsonb,
    tool_summary jsonb NOT NULL DEFAULT '[]'::jsonb,
    started_at timestamptz NULL,
    completed_at timestamptz NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (thread_id, idempotency_key)
);

CREATE TABLE IF NOT EXISTS app.department_ai_messages (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    thread_id uuid NOT NULL REFERENCES app.department_ai_threads(id) ON DELETE CASCADE,
    run_id uuid NULL REFERENCES app.department_ai_runs(id) ON DELETE SET NULL,
    role text NOT NULL CHECK (role IN ('officer', 'assistant', 'system')),
    content text NOT NULL CHECK (length(content) <= 24576),
    tool_calls_summary jsonb NOT NULL DEFAULT '[]'::jsonb,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_dept_ai_threads_owner_dept
    ON app.department_ai_threads (owner_user_id, department_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_dept_ai_runs_thread_created
    ON app.department_ai_runs (thread_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_dept_ai_runs_actor_status
    ON app.department_ai_runs (actor_user_id, status, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_dept_ai_messages_thread_created
    ON app.department_ai_messages (thread_id, created_at ASC);
CREATE UNIQUE INDEX IF NOT EXISTS uq_dept_ai_messages_run_assistant
    ON app.department_ai_messages (run_id)
    WHERE run_id IS NOT NULL AND role = 'assistant';

-- Durable LangGraph Checkpoints & Tool Invocation Idempotency Tables
CREATE TABLE IF NOT EXISTS app.department_ai_checkpoints (
    run_id uuid NOT NULL REFERENCES app.department_ai_runs(id) ON DELETE CASCADE,
    checkpoint_ns text NOT NULL DEFAULT '',
    checkpoint_id text NOT NULL,
    parent_checkpoint_id text NULL,
    checkpoint_type text NOT NULL,
    checkpoint_b64 text NOT NULL,
    metadata_type text NOT NULL,
    metadata_b64 text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, checkpoint_ns, checkpoint_id)
);

CREATE TABLE IF NOT EXISTS app.department_ai_checkpoint_blobs (
    run_id uuid NOT NULL REFERENCES app.department_ai_runs(id) ON DELETE CASCADE,
    checkpoint_ns text NOT NULL DEFAULT '',
    channel text NOT NULL,
    version text NOT NULL,
    value_type text NOT NULL,
    value_b64 text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, checkpoint_ns, channel, version)
);

CREATE TABLE IF NOT EXISTS app.department_ai_checkpoint_writes (
    run_id uuid NOT NULL REFERENCES app.department_ai_runs(id) ON DELETE CASCADE,
    checkpoint_ns text NOT NULL DEFAULT '',
    checkpoint_id text NOT NULL,
    task_id text NOT NULL,
    idx integer NOT NULL,
    channel text NOT NULL,
    value_type text NOT NULL,
    value_b64 text NOT NULL,
    task_path text NOT NULL DEFAULT '',
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, checkpoint_ns, checkpoint_id, task_id, idx)
);

CREATE TABLE IF NOT EXISTS app.department_ai_tool_invocations (
    run_id uuid NOT NULL REFERENCES app.department_ai_runs(id) ON DELETE CASCADE,
    call_id text NOT NULL,
    tool_name text NOT NULL,
    is_read_only boolean NOT NULL DEFAULT true,
    status text NOT NULL CHECK (status IN ('started', 'succeeded', 'denied', 'failed', 'uncertain')),
    receipt_json jsonb NULL,
    result_json jsonb NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, call_id)
);

DROP TRIGGER IF EXISTS trg_dept_ai_tool_invocations_touch ON app.department_ai_tool_invocations;
CREATE TRIGGER trg_dept_ai_tool_invocations_touch
    BEFORE UPDATE ON app.department_ai_tool_invocations
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

REVOKE ALL ON TABLE app.department_ai_checkpoints FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE app.department_ai_checkpoint_blobs FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE app.department_ai_checkpoint_writes FROM PUBLIC, anon, authenticated;
REVOKE ALL ON TABLE app.department_ai_tool_invocations FROM PUBLIC, anon, authenticated;
ALTER TABLE app.department_ai_checkpoints ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_ai_checkpoints FORCE ROW LEVEL SECURITY;
ALTER TABLE app.department_ai_checkpoint_blobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_ai_checkpoint_blobs FORCE ROW LEVEL SECURITY;
ALTER TABLE app.department_ai_checkpoint_writes ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_ai_checkpoint_writes FORCE ROW LEVEL SECURITY;
ALTER TABLE app.department_ai_tool_invocations ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_ai_tool_invocations FORCE ROW LEVEL SECURITY;

-- Touch triggers
DROP TRIGGER IF EXISTS trg_dept_ai_threads_touch ON app.department_ai_threads;
CREATE TRIGGER trg_dept_ai_threads_touch
    BEFORE UPDATE ON app.department_ai_threads
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

DROP TRIGGER IF EXISTS trg_dept_ai_runs_touch ON app.department_ai_runs;
CREATE TRIGGER trg_dept_ai_runs_touch
    BEFORE UPDATE ON app.department_ai_runs
    FOR EACH ROW
    EXECUTE FUNCTION app.touch_department_ai_updated_at();

-- Grants & RLS
REVOKE ALL ON TABLE app.department_ai_threads FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.department_ai_runs FROM PUBLIC, anon;
REVOKE ALL ON TABLE app.department_ai_messages FROM PUBLIC, anon;

GRANT SELECT, INSERT, UPDATE ON TABLE app.department_ai_threads TO authenticated;
GRANT SELECT ON TABLE app.department_ai_runs TO authenticated;
GRANT SELECT, INSERT ON TABLE app.department_ai_messages TO authenticated;

ALTER TABLE app.department_ai_threads ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_ai_threads FORCE ROW LEVEL SECURITY;
ALTER TABLE app.department_ai_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_ai_runs FORCE ROW LEVEL SECURITY;
ALTER TABLE app.department_ai_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.department_ai_messages FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS dept_ai_threads_owner_all ON app.department_ai_threads;
CREATE POLICY dept_ai_threads_owner_all ON app.department_ai_threads
    FOR ALL TO authenticated
    USING (
        owner_user_id = app.current_actor_id()
        AND EXISTS (
            SELECT 1
            FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('officer', 'supervisor', 'admin')
              AND sa.department_id = department_ai_threads.department_id
        )
    )
    WITH CHECK (
        owner_user_id = app.current_actor_id()
        AND EXISTS (
            SELECT 1
            FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('officer', 'supervisor', 'admin')
              AND sa.department_id = department_ai_threads.department_id
        )
    );

DROP POLICY IF EXISTS dept_ai_runs_owner_select ON app.department_ai_runs;
CREATE POLICY dept_ai_runs_owner_select ON app.department_ai_runs
    FOR SELECT TO authenticated
    USING (
        actor_user_id = app.current_actor_id()
        AND EXISTS (
            SELECT 1
            FROM app.staff_assignments sa
            WHERE sa.user_id = app.current_actor_id()
              AND sa.is_active = true
              AND sa.role IN ('officer', 'supervisor', 'admin')
              AND sa.department_id = department_ai_runs.department_id
        )
    );

DROP POLICY IF EXISTS dept_ai_messages_owner_select ON app.department_ai_messages;
CREATE POLICY dept_ai_messages_owner_select ON app.department_ai_messages
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM app.department_ai_threads t
            WHERE t.id = department_ai_messages.thread_id
              AND t.owner_user_id = app.current_actor_id()
        )
    );

DROP POLICY IF EXISTS dept_ai_messages_owner_insert ON app.department_ai_messages;
CREATE POLICY dept_ai_messages_owner_insert ON app.department_ai_messages
    FOR INSERT TO authenticated
    WITH CHECK (
        role IN ('officer', 'assistant')
        AND EXISTS (
            SELECT 1
            FROM app.department_ai_threads t
            WHERE t.id = department_ai_messages.thread_id
              AND t.owner_user_id = app.current_actor_id()
        )
    );

-- Allow thread owners to inspect execution events & workflow runs linked to their AI runs
DROP POLICY IF EXISTS workflow_runs_dept_ai_owner_select ON app.workflow_runs;
CREATE POLICY workflow_runs_dept_ai_owner_select ON app.workflow_runs
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM app.department_ai_runs r
            WHERE r.workflow_run_id = app.workflow_runs.id
              AND r.actor_user_id = app.current_actor_id()
        )
    );

DROP POLICY IF EXISTS execution_events_dept_ai_owner_select ON app.execution_events;
CREATE POLICY execution_events_dept_ai_owner_select ON app.execution_events
    FOR SELECT TO authenticated
    USING (
        EXISTS (
            SELECT 1
            FROM app.department_ai_runs r
            WHERE r.workflow_run_id = app.execution_events.workflow_run_id
              AND r.actor_user_id = app.current_actor_id()
        )
    );

-- Server-authorized SECURITY DEFINER execution helpers (pins revision & writes workflow_runs / workflow_jobs / execution_events)
CREATE OR REPLACE FUNCTION app.start_department_ai_run(
    p_thread_id uuid,
    p_idempotency_key text DEFAULT NULL
)
RETURNS TABLE (
    run_id uuid,
    workflow_run_id uuid,
    workflow_job_id uuid,
    correlation_id uuid,
    department_id uuid,
    department_agent_id uuid,
    published_revision_id uuid,
    published_revision_number integer,
    config_snapshot jsonb,
    employee_status text,
    deduplicated boolean,
    existing_status text
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_thread app.department_ai_threads%ROWTYPE;
    v_agent app.department_agents%ROWTYPE;
    v_rev app.department_agent_revisions%ROWTYPE;
    v_existing app.department_ai_runs%ROWTYPE;
    v_wf_run_id uuid;
    v_wf_job_id uuid;
    v_corr_id uuid;
    v_run_id uuid;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_thread
    FROM app.department_ai_threads t
    WHERE t.id = p_thread_id
    FOR UPDATE;

    IF NOT FOUND OR v_thread.owner_user_id <> v_actor_id THEN
        RAISE EXCEPTION 'Conversation thread not found or unauthorized.' USING ERRCODE = '42501';
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM app.staff_assignments sa
        WHERE sa.user_id = v_actor_id
          AND sa.is_active = true
          AND sa.role IN ('officer', 'supervisor', 'admin')
          AND sa.department_id = v_thread.department_id
    ) THEN
        RAISE EXCEPTION 'Active department staff assignment required.' USING ERRCODE = '42501';
    END IF;

    IF p_idempotency_key IS NOT NULL THEN
        SELECT * INTO v_existing
        FROM app.department_ai_runs r
        WHERE r.thread_id = p_thread_id
          AND r.idempotency_key = p_idempotency_key;
        IF FOUND THEN
            SELECT * INTO v_rev
            FROM app.department_agent_revisions rev
            WHERE rev.id = v_existing.published_revision_id;

            SELECT * INTO v_agent
            FROM app.department_agents da
            WHERE da.id = v_existing.department_agent_id;

            RETURN QUERY SELECT
                v_existing.id,
                v_existing.workflow_run_id,
                v_existing.workflow_job_id,
                v_existing.correlation_id,
                v_existing.department_id,
                v_existing.department_agent_id,
                v_existing.published_revision_id,
                v_existing.published_revision_number,
                v_rev.config_snapshot,
                v_agent.status,
                true,
                v_existing.status;
            RETURN;
        END IF;
    END IF;

    SELECT * INTO v_agent
    FROM app.department_agents da
    WHERE da.department_id = v_thread.department_id;

    IF NOT FOUND OR v_agent.active_published_revision_id IS NULL THEN
        RAISE EXCEPTION 'Department AI employee has no active published revision.' USING ERRCODE = 'P0002';
    END IF;

    IF v_agent.status <> 'active' THEN
        RAISE EXCEPTION 'Department AI employee is currently % and cannot accept runs.', v_agent.status
            USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_rev
    FROM app.department_agent_revisions rev
    WHERE rev.id = v_agent.active_published_revision_id;

    IF COALESCE(v_rev.config_snapshot->>'scope_mode', 'department_all') = 'selected_jurisdictions'
       AND NOT EXISTS (
           SELECT 1
           FROM app.staff_assignments sa
           WHERE sa.user_id = v_actor_id
             AND sa.is_active = true
             AND sa.role IN ('officer', 'supervisor', 'admin')
             AND sa.department_id = v_thread.department_id
             AND (
                 sa.jurisdiction_id IS NULL
                 OR EXISTS (
                     SELECT 1
                     FROM jsonb_array_elements_text(COALESCE(v_rev.config_snapshot->'jurisdiction_ids', '[]'::jsonb)) AS jid(val)
                     WHERE jid.val = sa.jurisdiction_id::text
                 )
             )
       ) THEN
        RAISE EXCEPTION 'Published AI employee scope does not cover your jurisdiction.' USING ERRCODE = '42501';
    END IF;

    v_corr_id := gen_random_uuid();

    INSERT INTO app.workflow_runs (grievance_id, workflow_name, status, correlation_id, started_at)
    VALUES (v_thread.grievance_id, 'department_ai_turn', 'RUNNING', v_corr_id, now())
    RETURNING id INTO v_wf_run_id;

    INSERT INTO app.workflow_jobs (
        job_type, grievance_id, workflow_run_id, idempotency_key,
        status, attempt_count, lease_owner, lease_until
    )
    VALUES (
        'department_ai_turn',
        v_thread.grievance_id,
        v_wf_run_id,
        COALESCE(p_idempotency_key, v_corr_id::text),
        'LEASED',
        1,
        'department-ai-runtime',
        now() + interval '5 minutes'
    )
    RETURNING id INTO v_wf_job_id;

    INSERT INTO app.department_ai_runs (
        thread_id, department_id, department_agent_id,
        published_revision_id, published_revision_number,
        workflow_run_id, workflow_job_id, correlation_id,
        actor_user_id, idempotency_key, status,
        model_provider, model_name, started_at
    )
    VALUES (
        v_thread.id, v_thread.department_id, v_agent.id,
        v_rev.id, v_rev.revision_number,
        v_wf_run_id, v_wf_job_id, v_corr_id,
        v_actor_id, p_idempotency_key, 'running',
        COALESCE(v_rev.config_snapshot->>'model_provider', 'google_gemini'),
        COALESCE(v_rev.config_snapshot->>'model_name', 'gemini-2.5-flash'),
        now()
    )
    RETURNING id INTO v_run_id;

    INSERT INTO app.execution_events (
        workflow_run_id, grievance_id, event_type,
        actor_kind, actor_id, correlation_id, safe_payload
    )
    VALUES (
        v_wf_run_id,
        v_thread.grievance_id,
        'department_ai.run_started',
        'agent',
        v_agent.id::text,
        v_corr_id,
        jsonb_build_object(
            'run_id', v_run_id,
            'published_revision_id', v_rev.id,
            'published_revision_number', v_rev.revision_number,
            'model_provider', v_rev.config_snapshot->>'model_provider',
            'model_name', v_rev.config_snapshot->>'model_name'
        )
    );

    RETURN QUERY SELECT
        v_run_id,
        v_wf_run_id,
        v_wf_job_id,
        v_corr_id,
        v_thread.department_id,
        v_agent.id,
        v_rev.id,
        v_rev.revision_number,
        v_rev.config_snapshot,
        v_agent.status,
        false,
        'running'::text;
END;
$$;

CREATE OR REPLACE FUNCTION app.record_department_ai_execution_event(
    p_run_id uuid,
    p_event_type text,
    p_safe_payload jsonb DEFAULT '{}'::jsonb,
    p_checkpoint_state jsonb DEFAULT NULL,
    p_steps_used integer DEFAULT NULL,
    p_tool_calls_used integer DEFAULT NULL
)
RETURNS bigint
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_run app.department_ai_runs%ROWTYPE;
    v_grievance_id uuid;
    v_seq_id bigint;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_run
    FROM app.department_ai_runs r
    WHERE r.id = p_run_id
    FOR UPDATE;

    IF NOT FOUND OR v_run.actor_user_id <> v_actor_id THEN
        RAISE EXCEPTION 'Run not found or unauthorized.' USING ERRCODE = '42501';
    END IF;

    SELECT t.grievance_id INTO v_grievance_id
    FROM app.department_ai_threads t
    WHERE t.id = v_run.thread_id;

    INSERT INTO app.execution_events (
        workflow_run_id, grievance_id, event_type,
        actor_kind, actor_id, correlation_id, safe_payload
    )
    VALUES (
        v_run.workflow_run_id,
        v_grievance_id,
        p_event_type,
        'agent',
        v_run.department_agent_id::text,
        v_run.correlation_id,
        COALESCE(p_safe_payload, '{}'::jsonb) || jsonb_build_object('run_id', p_run_id)
    )
    RETURNING seq_id INTO v_seq_id;

    UPDATE app.department_ai_runs
    SET checkpoint_state = COALESCE(p_checkpoint_state, checkpoint_state),
        steps_used = COALESCE(p_steps_used, steps_used),
        tool_calls_used = COALESCE(p_tool_calls_used, tool_calls_used)
    WHERE id = p_run_id;

    RETURN v_seq_id;
END;
$$;

CREATE OR REPLACE FUNCTION app.finish_department_ai_run(
    p_run_id uuid,
    p_status text,
    p_steps_used integer,
    p_tool_calls_used integer,
    p_duration_ms integer,
    p_error_code text DEFAULT NULL,
    p_error_detail text DEFAULT NULL,
    p_checkpoint_state jsonb DEFAULT '{}'::jsonb,
    p_tool_summary jsonb DEFAULT '[]'::jsonb,
    p_elapsed_active_ms integer DEFAULT NULL
)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_run app.department_ai_runs%ROWTYPE;
    v_wf_status text;
    v_job_status text;
    v_grievance_id uuid;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_run
    FROM app.department_ai_runs r
    WHERE r.id = p_run_id
    FOR UPDATE;

    IF NOT FOUND OR v_run.actor_user_id <> v_actor_id THEN
        RAISE EXCEPTION 'Run not found or unauthorized.' USING ERRCODE = '42501';
    END IF;

    v_wf_status := CASE p_status
        WHEN 'completed' THEN 'SUCCEEDED'
        WHEN 'waiting_for_input' THEN 'WAITING_HUMAN'
        WHEN 'interrupted' THEN 'WAITING_HUMAN'
        WHEN 'cancelled' THEN 'CANCELLED'
        WHEN 'queued' THEN 'QUEUED'
        WHEN 'running' THEN 'RUNNING'
        ELSE 'FAILED'
    END;
    v_job_status := CASE p_status
        WHEN 'completed' THEN 'COMPLETED'
        WHEN 'waiting_for_input' THEN 'COMPLETED'
        WHEN 'interrupted' THEN 'RETRY_WAIT'
        ELSE 'FAILED'
    END;

    UPDATE app.department_ai_runs
    SET status = p_status,
        steps_used = p_steps_used,
        tool_calls_used = p_tool_calls_used,
        elapsed_active_ms = COALESCE(p_elapsed_active_ms, elapsed_active_ms),
        resumable = (p_status = 'interrupted'),
        duration_ms = p_duration_ms,
        error_code = p_error_code,
        error_detail = left(p_error_detail, 1000),
        checkpoint_state = COALESCE(p_checkpoint_state, '{}'::jsonb),
        tool_summary = COALESCE(p_tool_summary, '[]'::jsonb),
        completed_at = CASE WHEN p_status IN ('completed', 'failed', 'cancelled') THEN now() ELSE NULL END
    WHERE id = p_run_id;

    UPDATE app.workflow_runs
    SET status = v_wf_status,
        completed_at = CASE WHEN v_wf_status IN ('SUCCEEDED', 'FAILED', 'CANCELLED') THEN now() ELSE NULL END,
        updated_at = now()
    WHERE id = v_run.workflow_run_id;

    IF v_run.workflow_job_id IS NOT NULL THEN
        UPDATE app.workflow_jobs
        SET status = v_job_status,
            last_error_code = p_error_code,
            updated_at = now()
        WHERE id = v_run.workflow_job_id;
    END IF;

    SELECT t.grievance_id INTO v_grievance_id
    FROM app.department_ai_threads t
    WHERE t.id = v_run.thread_id;

    INSERT INTO app.execution_events (
        workflow_run_id, grievance_id, event_type,
        actor_kind, actor_id, correlation_id, safe_payload
    )
    VALUES (
        v_run.workflow_run_id,
        v_grievance_id,
        CASE WHEN p_status = 'completed' THEN 'department_ai.run_completed'
             WHEN p_status = 'waiting_for_input' THEN 'department_ai.run_waiting_for_input'
             ELSE 'department_ai.run_failed'
        END,
        'agent',
        v_run.department_agent_id::text,
        v_run.correlation_id,
        jsonb_strip_nulls(jsonb_build_object(
            'run_id', p_run_id,
            'status', p_status,
            'steps_used', p_steps_used,
            'tool_calls_used', p_tool_calls_used,
            'duration_ms', p_duration_ms,
            'error_code', p_error_code
        ))
    );
END;
$$;

REVOKE ALL ON FUNCTION app.start_department_ai_run(uuid, text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.start_department_ai_run(uuid, text) TO authenticated;
REVOKE ALL ON FUNCTION app.record_department_ai_execution_event(uuid, text, jsonb, jsonb, integer, integer) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.record_department_ai_execution_event(uuid, text, jsonb, jsonb, integer, integer) TO authenticated;
REVOKE ALL ON FUNCTION app.finish_department_ai_run(uuid, text, integer, integer, integer, text, text, jsonb, jsonb, integer) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.finish_department_ai_run(uuid, text, integer, integer, integer, text, text, jsonb, jsonb, integer) TO authenticated;

CREATE OR REPLACE FUNCTION app.put_department_ai_checkpoint(
    p_run_id uuid,
    p_checkpoint_ns text,
    p_checkpoint_id text,
    p_parent_checkpoint_id text,
    p_checkpoint_type text,
    p_checkpoint_b64 text,
    p_metadata_type text,
    p_metadata_b64 text,
    p_blobs jsonb DEFAULT '[]'::jsonb
)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_run app.department_ai_runs%ROWTYPE;
    v_blob jsonb;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_run FROM app.department_ai_runs r WHERE r.id = p_run_id;
    IF NOT FOUND OR v_run.actor_user_id <> v_actor_id THEN
        RAISE EXCEPTION 'Run not found or unauthorized.' USING ERRCODE = '42501';
    END IF;

    FOR v_blob IN SELECT * FROM jsonb_array_elements(COALESCE(p_blobs, '[]'::jsonb))
    LOOP
        INSERT INTO app.department_ai_checkpoint_blobs (
            run_id, checkpoint_ns, channel, version, value_type, value_b64
        )
        VALUES (
            p_run_id,
            COALESCE(p_checkpoint_ns, ''),
            v_blob->>'channel',
            v_blob->>'version',
            v_blob->>'value_type',
            v_blob->>'value_b64'
        )
        ON CONFLICT (run_id, checkpoint_ns, channel, version) DO UPDATE
            SET value_type = EXCLUDED.value_type,
                value_b64 = EXCLUDED.value_b64;
    END LOOP;

    INSERT INTO app.department_ai_checkpoints (
        run_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id,
        checkpoint_type, checkpoint_b64, metadata_type, metadata_b64
    )
    VALUES (
        p_run_id,
        COALESCE(p_checkpoint_ns, ''),
        p_checkpoint_id,
        p_parent_checkpoint_id,
        p_checkpoint_type,
        p_checkpoint_b64,
        p_metadata_type,
        p_metadata_b64
    )
    ON CONFLICT (run_id, checkpoint_ns, checkpoint_id) DO UPDATE
        SET parent_checkpoint_id = EXCLUDED.parent_checkpoint_id,
            checkpoint_type = EXCLUDED.checkpoint_type,
            checkpoint_b64 = EXCLUDED.checkpoint_b64,
            metadata_type = EXCLUDED.metadata_type,
            metadata_b64 = EXCLUDED.metadata_b64;
END;
$$;

CREATE OR REPLACE FUNCTION app.put_department_ai_checkpoint_writes(
    p_run_id uuid,
    p_checkpoint_ns text,
    p_checkpoint_id text,
    p_task_id text,
    p_task_path text,
    p_writes jsonb
)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_run app.department_ai_runs%ROWTYPE;
    v_w jsonb;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_run FROM app.department_ai_runs r WHERE r.id = p_run_id;
    IF NOT FOUND OR v_run.actor_user_id <> v_actor_id THEN
        RAISE EXCEPTION 'Run not found or unauthorized.' USING ERRCODE = '42501';
    END IF;

    FOR v_w IN SELECT * FROM jsonb_array_elements(COALESCE(p_writes, '[]'::jsonb))
    LOOP
        INSERT INTO app.department_ai_checkpoint_writes (
            run_id, checkpoint_ns, checkpoint_id, task_id, idx,
            channel, value_type, value_b64, task_path
        )
        VALUES (
            p_run_id,
            COALESCE(p_checkpoint_ns, ''),
            p_checkpoint_id,
            p_task_id,
            (v_w->>'idx')::integer,
            v_w->>'channel',
            v_w->>'value_type',
            v_w->>'value_b64',
            COALESCE(p_task_path, '')
        )
        ON CONFLICT (run_id, checkpoint_ns, checkpoint_id, task_id, idx) DO NOTHING;
    END LOOP;
END;
$$;

CREATE OR REPLACE FUNCTION app.load_department_ai_checkpoint_bundle(
    p_run_id uuid,
    p_checkpoint_ns text DEFAULT ''
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_run app.department_ai_runs%ROWTYPE;
    v_ckpts jsonb;
    v_blobs jsonb;
    v_writes jsonb;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_run FROM app.department_ai_runs r WHERE r.id = p_run_id;
    IF NOT FOUND OR v_run.actor_user_id <> v_actor_id THEN
        RAISE EXCEPTION 'Run not found or unauthorized.' USING ERRCODE = '42501';
    END IF;

    SELECT COALESCE(jsonb_agg(
        jsonb_build_object(
            'checkpoint_ns', c.checkpoint_ns,
            'checkpoint_id', c.checkpoint_id,
            'parent_checkpoint_id', c.parent_checkpoint_id,
            'checkpoint_type', c.checkpoint_type,
            'checkpoint_b64', c.checkpoint_b64,
            'metadata_type', c.metadata_type,
            'metadata_b64', c.metadata_b64
        ) ORDER BY c.checkpoint_id DESC
    ), '[]'::jsonb)
    INTO v_ckpts
    FROM app.department_ai_checkpoints c
    WHERE c.run_id = p_run_id
      AND (p_checkpoint_ns IS NULL OR c.checkpoint_ns = p_checkpoint_ns);

    SELECT COALESCE(jsonb_agg(
        jsonb_build_object(
            'checkpoint_ns', b.checkpoint_ns,
            'channel', b.channel,
            'version', b.version,
            'value_type', b.value_type,
            'value_b64', b.value_b64
        )
    ), '[]'::jsonb)
    INTO v_blobs
    FROM app.department_ai_checkpoint_blobs b
    WHERE b.run_id = p_run_id
      AND (p_checkpoint_ns IS NULL OR b.checkpoint_ns = p_checkpoint_ns);

    SELECT COALESCE(jsonb_agg(
        jsonb_build_object(
            'checkpoint_ns', w.checkpoint_ns,
            'checkpoint_id', w.checkpoint_id,
            'task_id', w.task_id,
            'idx', w.idx,
            'channel', w.channel,
            'value_type', w.value_type,
            'value_b64', w.value_b64,
            'task_path', w.task_path
        ) ORDER BY w.checkpoint_id, w.task_id, w.idx
    ), '[]'::jsonb)
    INTO v_writes
    FROM app.department_ai_checkpoint_writes w
    WHERE w.run_id = p_run_id
      AND (p_checkpoint_ns IS NULL OR w.checkpoint_ns = p_checkpoint_ns);

    RETURN jsonb_build_object(
        'checkpoints', v_ckpts,
        'blobs', v_blobs,
        'writes', v_writes
    );
END;
$$;

CREATE OR REPLACE FUNCTION app.record_department_ai_tool_invocation(
    p_run_id uuid,
    p_call_id text,
    p_tool_name text,
    p_is_read_only boolean,
    p_status text,
    p_receipt_json jsonb DEFAULT NULL,
    p_result_json jsonb DEFAULT NULL
)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_run app.department_ai_runs%ROWTYPE;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_run FROM app.department_ai_runs r WHERE r.id = p_run_id;
    IF NOT FOUND OR v_run.actor_user_id <> v_actor_id THEN
        RAISE EXCEPTION 'Run not found or unauthorized.' USING ERRCODE = '42501';
    END IF;

    INSERT INTO app.department_ai_tool_invocations (
        run_id, call_id, tool_name, is_read_only, status, receipt_json, result_json
    )
    VALUES (
        p_run_id, p_call_id, p_tool_name, p_is_read_only, p_status, p_receipt_json, p_result_json
    )
    ON CONFLICT (run_id, call_id) DO UPDATE
        SET status = EXCLUDED.status,
            receipt_json = COALESCE(EXCLUDED.receipt_json, app.department_ai_tool_invocations.receipt_json),
            result_json = COALESCE(EXCLUDED.result_json, app.department_ai_tool_invocations.result_json),
            updated_at = now();
END;
$$;

CREATE OR REPLACE FUNCTION app.get_department_ai_tool_invocation(
    p_run_id uuid,
    p_call_id text
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_run app.department_ai_runs%ROWTYPE;
    v_inv app.department_ai_tool_invocations%ROWTYPE;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_run FROM app.department_ai_runs r WHERE r.id = p_run_id;
    IF NOT FOUND OR v_run.actor_user_id <> v_actor_id THEN
        RAISE EXCEPTION 'Run not found or unauthorized.' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_inv
    FROM app.department_ai_tool_invocations ti
    WHERE ti.run_id = p_run_id AND ti.call_id = p_call_id;

    IF NOT FOUND THEN
        RETURN NULL;
    END IF;

    RETURN jsonb_build_object(
        'call_id', v_inv.call_id,
        'tool_name', v_inv.tool_name,
        'is_read_only', v_inv.is_read_only,
        'status', v_inv.status,
        'receipt_json', v_inv.receipt_json,
        'result_json', v_inv.result_json
    );
END;
$$;

CREATE OR REPLACE FUNCTION app.reconcile_interrupted_department_ai_run(
    p_run_id uuid
)
RETURNS text
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_run app.department_ai_runs%ROWTYPE;
    v_grievance_id uuid;
    v_has_checkpoint boolean := false;
    v_has_uncertain_write boolean := false;
    v_new_status text;
    v_err_code text;
    v_err_detail text;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_run FROM app.department_ai_runs r WHERE r.id = p_run_id FOR UPDATE;
    IF NOT FOUND OR v_run.actor_user_id <> v_actor_id THEN
        RAISE EXCEPTION 'Run not found or unauthorized.' USING ERRCODE = '42501';
    END IF;

    IF v_run.status NOT IN ('running', 'queued') THEN
        RETURN v_run.status;
    END IF;

    SELECT EXISTS (
        SELECT 1 FROM app.department_ai_checkpoints c WHERE c.run_id = p_run_id
    ) INTO v_has_checkpoint;

    SELECT EXISTS (
        SELECT 1
        FROM app.department_ai_tool_invocations ti
        WHERE ti.run_id = p_run_id
          AND ti.is_read_only = false
          AND ti.status IN ('started', 'uncertain')
    ) INTO v_has_uncertain_write;

    UPDATE app.department_ai_tool_invocations
    SET status = 'uncertain', updated_at = now()
    WHERE run_id = p_run_id AND is_read_only = false AND status = 'started';

    IF v_has_checkpoint AND NOT v_has_uncertain_write THEN
        v_new_status := 'interrupted';
        v_err_code := 'INTERRUPTED_RESUMABLE';
        v_err_detail := 'Run was interrupted before completion and has a durable checkpoint ready to resume.';
    ELSE
        v_new_status := 'failed';
        v_err_code := CASE WHEN v_has_uncertain_write THEN 'INTERRUPTED_UNCERTAIN' ELSE 'INTERRUPTED_NO_CHECKPOINT' END;
        v_err_detail := CASE
            WHEN v_has_uncertain_write THEN 'Run stopped during a non-idempotent operation; blind retry is blocked.'
            ELSE 'Run stopped before saving a resumable checkpoint.'
        END;
    END IF;

    UPDATE app.department_ai_runs
    SET status = v_new_status,
        resumable = (v_new_status = 'interrupted'),
        error_code = v_err_code,
        error_detail = v_err_detail,
        completed_at = CASE WHEN v_new_status = 'failed' THEN now() ELSE NULL END
    WHERE id = p_run_id;

    UPDATE app.workflow_runs
    SET status = CASE WHEN v_new_status = 'interrupted' THEN 'WAITING_HUMAN' ELSE 'FAILED' END,
        completed_at = CASE WHEN v_new_status = 'failed' THEN now() ELSE NULL END,
        updated_at = now()
    WHERE id = v_run.workflow_run_id;

    IF v_run.workflow_job_id IS NOT NULL THEN
        UPDATE app.workflow_jobs
        SET status = CASE WHEN v_new_status = 'interrupted' THEN 'RETRY_WAIT' ELSE 'FAILED' END,
            last_error_code = v_err_code,
            updated_at = now()
        WHERE id = v_run.workflow_job_id;
    END IF;

    SELECT t.grievance_id INTO v_grievance_id
    FROM app.department_ai_threads t
    WHERE t.id = v_run.thread_id;

    INSERT INTO app.execution_events (
        workflow_run_id, grievance_id, event_type, actor_kind, actor_id, correlation_id, safe_payload
    )
    VALUES (
        v_run.workflow_run_id,
        v_grievance_id,
        CASE WHEN v_new_status = 'interrupted' THEN 'department_ai.run_interrupted' ELSE 'department_ai.run_failed' END,
        'agent',
        v_run.department_agent_id::text,
        v_run.correlation_id,
        jsonb_build_object(
            'run_id', p_run_id,
            'status', v_new_status,
            'resumable', (v_new_status = 'interrupted'),
            'error_code', v_err_code
        )
    );

    RETURN v_new_status;
END;
$$;

CREATE OR REPLACE FUNCTION app.resume_department_ai_run(
    p_run_id uuid
)
RETURNS TABLE (
    run_id uuid,
    thread_id uuid,
    workflow_run_id uuid,
    workflow_job_id uuid,
    correlation_id uuid,
    department_id uuid,
    department_agent_id uuid,
    published_revision_id uuid,
    published_revision_number integer,
    config_snapshot jsonb,
    employee_status text,
    elapsed_active_ms integer
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_run app.department_ai_runs%ROWTYPE;
    v_agent app.department_agents%ROWTYPE;
    v_rev app.department_agent_revisions%ROWTYPE;
    v_grievance_id uuid;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_run FROM app.department_ai_runs r WHERE r.id = p_run_id FOR UPDATE;
    IF NOT FOUND OR v_run.actor_user_id <> v_actor_id THEN
        RAISE EXCEPTION 'Run not found or unauthorized.' USING ERRCODE = '42501';
    END IF;

    IF NOT EXISTS (
        SELECT 1
        FROM app.staff_assignments sa
        WHERE sa.user_id = v_actor_id
          AND sa.is_active = true
          AND sa.role IN ('officer', 'supervisor', 'admin')
          AND sa.department_id = v_run.department_id
    ) THEN
        RAISE EXCEPTION 'Officer access to this department has been revoked.' USING ERRCODE = '42501';
    END IF;

    IF v_run.status <> 'interrupted' OR v_run.resumable IS NOT TRUE THEN
        RAISE EXCEPTION 'Run % is in status % and cannot be resumed.', p_run_id, v_run.status
            USING ERRCODE = 'P0002';
    END IF;

    SELECT * INTO v_agent FROM app.department_agents da WHERE da.id = v_run.department_agent_id;
    IF NOT FOUND OR v_agent.status <> 'active' THEN
        RAISE EXCEPTION 'Department AI employee is disabled and cannot resume runs.'
            USING ERRCODE = '42501';
    END IF;

    SELECT * INTO v_rev FROM app.department_agent_revisions rev WHERE rev.id = v_run.published_revision_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Pinned revision not found for run.' USING ERRCODE = 'P0002';
    END IF;

    IF COALESCE(v_rev.config_snapshot->>'scope_mode', 'department_all') = 'selected_jurisdictions'
       AND NOT EXISTS (
           SELECT 1
           FROM app.staff_assignments sa
           WHERE sa.user_id = v_actor_id
             AND sa.is_active = true
             AND sa.role IN ('officer', 'supervisor', 'admin')
             AND sa.department_id = v_run.department_id
             AND (
                 sa.jurisdiction_id IS NULL
                 OR EXISTS (
                     SELECT 1
                     FROM jsonb_array_elements_text(COALESCE(v_rev.config_snapshot->'jurisdiction_ids', '[]'::jsonb)) AS jid(val)
                     WHERE jid.val = sa.jurisdiction_id::text
                 )
             )
       ) THEN
        RAISE EXCEPTION 'Current jurisdiction assignment does not cover the pinned run scope.' USING ERRCODE = '42501';
    END IF;

    UPDATE app.department_ai_runs
    SET status = 'running',
        resumable = false,
        error_code = NULL,
        error_detail = NULL,
        started_at = now()
    WHERE id = p_run_id;

    UPDATE app.workflow_runs
    SET status = 'RUNNING', updated_at = now()
    WHERE id = v_run.workflow_run_id;

    IF v_run.workflow_job_id IS NOT NULL THEN
        UPDATE app.workflow_jobs
        SET status = 'LEASED',
            attempt_count = attempt_count + 1,
            lease_until = now() + interval '5 minutes',
            updated_at = now()
        WHERE id = v_run.workflow_job_id;
    END IF;

    SELECT t.grievance_id INTO v_grievance_id FROM app.department_ai_threads t WHERE t.id = v_run.thread_id;

    INSERT INTO app.execution_events (
        workflow_run_id, grievance_id, event_type, actor_kind, actor_id, correlation_id, safe_payload
    )
    VALUES (
        v_run.workflow_run_id,
        v_grievance_id,
        'department_ai.run_resumed',
        'agent',
        v_run.department_agent_id::text,
        v_run.correlation_id,
        jsonb_build_object(
            'run_id', p_run_id,
            'published_revision_id', v_run.published_revision_id,
            'published_revision_number', v_run.published_revision_number,
            'elapsed_active_ms', v_run.elapsed_active_ms
        )
    );

    RETURN QUERY SELECT
        v_run.id,
        v_run.thread_id,
        v_run.workflow_run_id,
        v_run.workflow_job_id,
        v_run.correlation_id,
        v_run.department_id,
        v_run.department_agent_id,
        v_run.published_revision_id,
        v_run.published_revision_number,
        v_rev.config_snapshot,
        v_agent.status,
        v_run.elapsed_active_ms;
END;
$$;

REVOKE ALL ON FUNCTION app.put_department_ai_checkpoint(uuid, text, text, text, text, text, text, text, jsonb) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.put_department_ai_checkpoint(uuid, text, text, text, text, text, text, text, jsonb) TO authenticated;
REVOKE ALL ON FUNCTION app.put_department_ai_checkpoint_writes(uuid, text, text, text, text, jsonb) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.put_department_ai_checkpoint_writes(uuid, text, text, text, text, jsonb) TO authenticated;
REVOKE ALL ON FUNCTION app.load_department_ai_checkpoint_bundle(uuid, text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.load_department_ai_checkpoint_bundle(uuid, text) TO authenticated;
REVOKE ALL ON FUNCTION app.record_department_ai_tool_invocation(uuid, text, text, boolean, text, jsonb, jsonb) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.record_department_ai_tool_invocation(uuid, text, text, boolean, text, jsonb, jsonb) TO authenticated;
REVOKE ALL ON FUNCTION app.get_department_ai_tool_invocation(uuid, text) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.get_department_ai_tool_invocation(uuid, text) TO authenticated;
REVOKE ALL ON FUNCTION app.reconcile_interrupted_department_ai_run(uuid) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.reconcile_interrupted_department_ai_run(uuid) TO authenticated;
REVOKE ALL ON FUNCTION app.resume_department_ai_run(uuid) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.resume_department_ai_run(uuid) TO authenticated;

CREATE OR REPLACE FUNCTION app.get_active_department_agent_id(
    p_department_id uuid
)
RETURNS uuid
LANGUAGE plpgsql
STABLE
SECURITY DEFINER
SET search_path = ''
AS $$
DECLARE
    v_actor_id uuid;
    v_has_access boolean := false;
    v_agent_id uuid;
BEGIN
    v_actor_id := app.current_actor_id();
    IF v_actor_id IS NULL THEN
        RAISE EXCEPTION 'Authenticated actor claim is required.' USING ERRCODE = '42501';
    END IF;

    SELECT EXISTS (
        SELECT 1
        FROM app.staff_assignments sa
        WHERE sa.user_id = v_actor_id
          AND sa.department_id = p_department_id
          AND sa.is_active = true
    ) INTO v_has_access;

    IF NOT v_has_access THEN
        RAISE EXCEPTION 'Active staff assignment required for this department.' USING ERRCODE = '42501';
    END IF;

    SELECT da.id INTO v_agent_id
    FROM app.department_agents da
    WHERE da.department_id = p_department_id
      AND da.status = 'active'
      AND da.active_published_revision_id IS NOT NULL
    LIMIT 1;

    RETURN v_agent_id;
END;
$$;

REVOKE ALL ON FUNCTION app.get_active_department_agent_id(uuid) FROM PUBLIC, anon;
GRANT EXECUTE ON FUNCTION app.get_active_department_agent_id(uuid) TO authenticated;
