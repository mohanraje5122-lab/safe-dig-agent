-- SafeDig Agent: schema. Idempotent, so it is safe to run on every deployment.
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS citext;

-- ---------------------------------------------------------------- identity
CREATE TABLE IF NOT EXISTS roles (
    id          serial PRIMARY KEY,
    code        text NOT NULL UNIQUE,
    name        text NOT NULL,
    description text NOT NULL DEFAULT '',
    is_system   boolean NOT NULL DEFAULT false
);

CREATE TABLE IF NOT EXISTS permissions (
    code        text PRIMARY KEY,
    category    text NOT NULL,
    description text NOT NULL
);

CREATE TABLE IF NOT EXISTS role_permissions (
    role_id         int  NOT NULL REFERENCES roles(id) ON DELETE CASCADE,
    permission_code text NOT NULL REFERENCES permissions(code) ON DELETE CASCADE,
    PRIMARY KEY (role_id, permission_code)
);

CREATE TABLE IF NOT EXISTS users (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_code            text NOT NULL UNIQUE,   -- the UserId used in folder file names
    full_name            text NOT NULL,
    email                citext NOT NULL UNIQUE,
    password_hash        text NOT NULL,
    role_id              int NOT NULL REFERENCES roles(id),
    is_active            boolean NOT NULL DEFAULT true,
    must_change_password boolean NOT NULL DEFAULT true,
    last_login_at        timestamptz,
    created_at           timestamptz NOT NULL DEFAULT now(),
    updated_at           timestamptz NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------ configuration
CREATE TABLE IF NOT EXISTS app_settings (
    key        text PRIMARY KEY,
    value      jsonb NOT NULL,
    updated_by uuid REFERENCES users(id) ON DELETE SET NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);

-- Values are Fernet ciphertext. Plain text never reaches the database.
CREATE TABLE IF NOT EXISTS app_secrets (
    name       text PRIMARY KEY,
    ciphertext text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS mailboxes (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name              text NOT NULL,
    provider          text NOT NULL CHECK (provider IN ('IMAP', 'GRAPH')),
    email_address     citext NOT NULL UNIQUE,
    host              text,
    port              int,
    use_ssl           boolean NOT NULL DEFAULT true,
    username          text,
    tenant_id         text,
    client_id         text,
    mail_folder       text NOT NULL DEFAULT 'INBOX',
    secret_ciphertext text,
    assigned_user_id  uuid REFERENCES users(id) ON DELETE SET NULL,
    poll_seconds      int NOT NULL DEFAULT 120,
    is_enabled        boolean NOT NULL DEFAULT true,
    last_polled_at    timestamptz,
    last_status       text,
    last_error        text,
    created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS intake_folders (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name              text NOT NULL,
    path              text NOT NULL UNIQUE,
    username          text,
    secret_ciphertext text,
    post_action       text NOT NULL DEFAULT 'MOVE' CHECK (post_action IN ('MOVE', 'KEEP')),
    poll_seconds      int NOT NULL DEFAULT 60,
    is_enabled        boolean NOT NULL DEFAULT true,
    last_polled_at    timestamptz,
    last_status       text,
    last_error        text,
    created_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS client_integration (
    id                     int PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    upload_format          text NOT NULL DEFAULT 'BASE64' CHECK (upload_format IN ('BASE64', 'PATH')),
    endpoint_url           text,
    auth_type              text NOT NULL DEFAULT 'NONE' CHECK (auth_type IN ('NONE', 'BEARER', 'API_KEY', 'BASIC')),
    auth_header            text NOT NULL DEFAULT 'X-Api-Key',
    auth_username          text,
    auth_secret_ciphertext text,
    timeout_seconds        int NOT NULL DEFAULT 60,
    max_retries            int NOT NULL DEFAULT 3,
    receiver_path          text,
    receiver_username      text,
    receiver_secret_ciphertext text,
    db_type                text,
    db_host                text,
    db_port                int,
    db_name                text,
    db_username            text,
    db_secret_ciphertext   text,
    updated_at             timestamptz NOT NULL DEFAULT now()
);

-- ------------------------------------------------------------------- metadata
-- One asset-owner table per document type, as agreed. Agents insert new owners.
CREATE TABLE IF NOT EXISTS meta_asset_owner_lsbud (
    id serial PRIMARY KEY, name text NOT NULL UNIQUE, aliases jsonb NOT NULL DEFAULT '[]', asset_type text,
    source text NOT NULL DEFAULT 'SEED', is_active boolean NOT NULL DEFAULT true, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS meta_asset_owner_gas      (LIKE meta_asset_owner_lsbud INCLUDING ALL);
CREATE TABLE IF NOT EXISTS meta_asset_owner_electric (LIKE meta_asset_owner_lsbud INCLUDING ALL);
CREATE TABLE IF NOT EXISTS meta_asset_owner_water    (LIKE meta_asset_owner_lsbud INCLUDING ALL);

CREATE TABLE IF NOT EXISTS question_definitions (
    id           serial PRIMARY KEY,
    doc_type     text NOT NULL,
    question_key text NOT NULL UNIQUE,
    question     text NOT NULL,
    guidance     text NOT NULL DEFAULT '',     -- what the vision agent should look for
    signals      jsonb NOT NULL DEFAULT '[]',  -- scanner signals that imply "Yes"
    needs_vision boolean NOT NULL DEFAULT false, -- part of the check can only be done by the vision model
    triggers_htp boolean NOT NULL DEFAULT true,
    sort_order   int NOT NULL DEFAULT 0,
    is_active    boolean NOT NULL DEFAULT true
);

-- ----------------------------------------------------------------- operations
CREATE TABLE IF NOT EXISTS orders (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    order_no        text NOT NULL UNIQUE,
    lsbud_ref       text,
    start_date      date,
    end_date        date,
    date_of_enquiry timestamp,
    site_location   text,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS documents (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    order_no            text,
    owner_user_id       uuid REFERENCES users(id) ON DELETE SET NULL,
    source_type         text NOT NULL CHECK (source_type IN ('EMAIL', 'FOLDER')),
    source_id           uuid,
    source_ref          text,
    sender              text,
    receiver            text,
    original_name       text NOT NULL,
    document_name       text,
    temp_path           text NOT NULL,
    sha256              text NOT NULL,
    size_bytes          bigint NOT NULL DEFAULT 0,
    page_count          int,
    doc_type            text,
    classification_confidence numeric(4,3),
    classification_method text,
    asset_owner         text,
    asset_owner_is_new  boolean NOT NULL DEFAULT false,
    date_requested      date,
    scheme_ref          text,
    htp_required        boolean,
    extracted           jsonb NOT NULL DEFAULT '{}',
    page_map            jsonb NOT NULL DEFAULT '[]',
    pipeline_stage      text NOT NULL DEFAULT 'RECEIVED',
    ocr_status          text NOT NULL DEFAULT 'PENDING',
    validation_status   text NOT NULL DEFAULT 'PENDING',
    confirmation_status text NOT NULL DEFAULT 'PENDING',
    upload_status       text NOT NULL DEFAULT 'NOT_READY',
    upload_triggered_by text,
    attempts            int NOT NULL DEFAULT 0,
    last_error          text,
    locked_at           timestamptz,
    received_at         timestamptz NOT NULL DEFAULT now(),
    updated_at          timestamptz NOT NULL DEFAULT now(),
    uploaded_at         timestamptz,
    UNIQUE (sha256, order_no)
);
CREATE INDEX IF NOT EXISTS ix_documents_stage ON documents (pipeline_stage, locked_at);
CREATE INDEX IF NOT EXISTS ix_documents_order ON documents (order_no);
CREATE INDEX IF NOT EXISTS ix_documents_owner ON documents (owner_user_id, received_at DESC);
CREATE INDEX IF NOT EXISTS ix_documents_sha ON documents (sha256);

-- The original email behind a document, matched on documents.source_id and source_ref.
CREATE TABLE IF NOT EXISTS email_messages (
    id               bigserial PRIMARY KEY,
    source_id        uuid NOT NULL,
    message_ref      text NOT NULL,
    subject          text,
    sender           text,
    recipients       jsonb NOT NULL DEFAULT '[]',
    sent_at          timestamptz,
    body             text,
    attachment_names jsonb NOT NULL DEFAULT '[]',
    saved_at         timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_id, message_ref)
);

CREATE TABLE IF NOT EXISTS job_lsbud_asset_owner (
    id             bigserial PRIMARY KEY,
    document_id    uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    order_no       text,
    asset_owner    text NOT NULL,
    asset_type     text,
    phone_email    text,
    emergency_only text,
    status         text
);
CREATE INDEX IF NOT EXISTS ix_job_lsbud_order ON job_lsbud_asset_owner (order_no);

CREATE TABLE IF NOT EXISTS document_questions (
    id            bigserial PRIMARY KEY,
    document_id   uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    question_key  text NOT NULL,
    question      text NOT NULL,
    scan_answer   text NOT NULL CHECK (scan_answer IN ('Yes', 'No', 'Unknown')),
    confidence    numeric(4,3) NOT NULL DEFAULT 0,
    source        text NOT NULL DEFAULT 'SCAN',
    reason        text NOT NULL DEFAULT '',
    evidence      jsonb NOT NULL DEFAULT '[]',
    triggers_htp  boolean NOT NULL DEFAULT true,
    sort_order    int NOT NULL DEFAULT 0,
    user_decision text CHECK (user_decision IN ('CORRECT', 'INCORRECT')),
    final_answer  text CHECK (final_answer IN ('Yes', 'No')),
    user_comment  text,
    location_page int,
    confirmed_by  uuid REFERENCES users(id) ON DELETE SET NULL,
    confirmed_at  timestamptz,
    UNIQUE (document_id, question_key)
);

CREATE TABLE IF NOT EXISTS validation_issues (
    id          bigserial PRIMARY KEY,
    document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    rule        text NOT NULL,
    severity    text NOT NULL CHECK (severity IN ('ERROR', 'WARNING', 'INFO')),
    message     text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_validation_doc ON validation_issues (document_id);

-- Reviewer corrections. The analyst reads these back as prompt memory.
CREATE TABLE IF NOT EXISTS agent_feedback (
    id             bigserial PRIMARY KEY,
    document_id    uuid REFERENCES documents(id) ON DELETE SET NULL,
    doc_type       text NOT NULL,
    question_key   text NOT NULL,
    asset_owner    text,
    scan_answer    text,
    correct_answer text NOT NULL,
    comment        text NOT NULL,
    page           int,
    created_by     uuid REFERENCES users(id) ON DELETE SET NULL,
    created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_feedback_q ON agent_feedback (question_key, created_at DESC);

CREATE TABLE IF NOT EXISTS agent_runs (
    id          bigserial PRIMARY KEY,
    document_id uuid REFERENCES documents(id) ON DELETE CASCADE,
    agent       text NOT NULL,
    status      text NOT NULL DEFAULT 'RUNNING',
    summary     text NOT NULL DEFAULT '',
    detail      jsonb NOT NULL DEFAULT '{}',
    tool_calls  int NOT NULL DEFAULT 0,
    llm_tokens  int NOT NULL DEFAULT 0,
    started_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz
);
CREATE INDEX IF NOT EXISTS ix_agent_runs_doc ON agent_runs (document_id, started_at);

CREATE TABLE IF NOT EXISTS intake_events (
    id          bigserial PRIMARY KEY,
    source_type text NOT NULL,
    source_id   uuid,
    source_name text,
    message_ref text,
    file_name   text,
    sender      text,
    subject     text,
    outcome     text NOT NULL CHECK (outcome IN ('ACCEPTED', 'REJECTED', 'DUPLICATE', 'IGNORED')),
    reason      text NOT NULL DEFAULT '',
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_intake_events_time ON intake_events (created_at DESC);
CREATE INDEX IF NOT EXISTS ix_intake_events_ref ON intake_events (source_id, message_ref);

-- Mail whose Intake log rows a demo reset cleared, so it is not read again.
CREATE TABLE IF NOT EXISTS intake_read_mail (
    source_id   uuid NOT NULL,
    message_ref text NOT NULL,
    PRIMARY KEY (source_id, message_ref)
);

CREATE TABLE IF NOT EXISTS upload_logs (
    id            bigserial PRIMARY KEY,
    order_no      text NOT NULL,
    document_ids  jsonb NOT NULL DEFAULT '[]',
    upload_format text NOT NULL,
    endpoint_url  text,
    status        text NOT NULL,
    http_status   int,
    attempts      int NOT NULL DEFAULT 1,
    response      text,
    triggered_by  text NOT NULL DEFAULT 'SYSTEM',
    created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_upload_logs_order ON upload_logs (order_no, created_at DESC);

CREATE TABLE IF NOT EXISTS audit_log (
    id         bigserial PRIMARY KEY,
    user_id    uuid REFERENCES users(id) ON DELETE SET NULL,
    action     text NOT NULL,
    entity     text,
    detail     jsonb NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------- later additions
-- Tables above are only created once, so existing databases get new columns here.
ALTER TABLE documents ADD COLUMN IF NOT EXISTS order_assigned boolean NOT NULL DEFAULT false;  -- a user typed the order number
ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS action text NOT NULL DEFAULT '';               -- what the agent is doing right now
ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS tool text;                                     -- the MCP tool behind that action
CREATE INDEX IF NOT EXISTS ix_agent_runs_time ON agent_runs (started_at DESC);
-- Manual upload screen: a signed-in user uploads documents by hand (source_type MANUAL).
ALTER TABLE documents DROP CONSTRAINT IF EXISTS documents_source_type_check;
ALTER TABLE documents ADD CONSTRAINT documents_source_type_check CHECK (source_type IN ('EMAIL', 'FOLDER', 'MANUAL'));
CREATE INDEX IF NOT EXISTS ix_documents_source ON documents (source_type, received_at DESC);
