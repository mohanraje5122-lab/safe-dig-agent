-- SafeDig Agent: stored procedures. All data access goes through these.
-- Implemented as functions because callers need result sets back.
-- CREATE OR REPLACE keeps the file safe to re-run.

-- ================================================================= users & roles
CREATE OR REPLACE FUNCTION sp_user_permissions(p_user_id uuid)
RETURNS TABLE (code text) LANGUAGE sql STABLE AS $$
    SELECT rp.permission_code FROM users u JOIN role_permissions rp ON rp.role_id = u.role_id WHERE u.id = p_user_id;
$$;

CREATE OR REPLACE FUNCTION sp_user_get_by_email(p_email text)
RETURNS TABLE (id uuid, user_code text, full_name text, email text, password_hash text, role_id int, role_code text,
               role_name text, is_active boolean, must_change_password boolean)
LANGUAGE sql STABLE AS $$
    SELECT u.id, u.user_code, u.full_name, u.email::text, u.password_hash, u.role_id, r.code, r.name, u.is_active, u.must_change_password
    FROM users u JOIN roles r ON r.id = u.role_id WHERE u.email = p_email::citext;
$$;

CREATE OR REPLACE FUNCTION sp_user_get_by_id(p_user_id uuid)
RETURNS TABLE (id uuid, user_code text, full_name text, email text, password_hash text, role_id int, role_code text,
               role_name text, is_active boolean, must_change_password boolean)
LANGUAGE sql STABLE AS $$
    SELECT u.id, u.user_code, u.full_name, u.email::text, u.password_hash, u.role_id, r.code, r.name, u.is_active, u.must_change_password
    FROM users u JOIN roles r ON r.id = u.role_id WHERE u.id = p_user_id;
$$;

CREATE OR REPLACE FUNCTION sp_user_find_owner(p_user_code text, p_email text)
RETURNS uuid LANGUAGE sql STABLE AS $$
    SELECT id FROM users
    WHERE is_active AND ((p_user_code IS NOT NULL AND lower(user_code) = lower(p_user_code))
       OR (p_email IS NOT NULL AND email = p_email::citext))
    LIMIT 1;
$$;

DROP FUNCTION IF EXISTS sp_user_list(text, int, int);
CREATE OR REPLACE FUNCTION sp_user_list(p_search text, p_page int, p_size int, p_role_id int DEFAULT NULL, p_is_active boolean DEFAULT NULL)
RETURNS TABLE (id uuid, user_code text, full_name text, email text, role_id int, role_name text, is_active boolean,
               must_change_password boolean, last_login_at timestamptz, created_at timestamptz, total bigint)
LANGUAGE sql STABLE AS $$
    SELECT u.id, u.user_code, u.full_name, u.email::text, u.role_id, r.name, u.is_active, u.must_change_password,
           u.last_login_at, u.created_at, count(*) OVER ()
    FROM users u JOIN roles r ON r.id = u.role_id
    WHERE (p_search IS NULL OR u.full_name ILIKE '%' || p_search || '%' OR u.email::text ILIKE '%' || p_search || '%'
           OR u.user_code ILIKE '%' || p_search || '%')
      AND (p_role_id IS NULL OR u.role_id = p_role_id)
      AND (p_is_active IS NULL OR u.is_active = p_is_active)
    ORDER BY u.full_name
    LIMIT p_size OFFSET (p_page - 1) * p_size;
$$;

CREATE OR REPLACE FUNCTION sp_user_assignable()
RETURNS TABLE (id uuid, user_code text, full_name text)
LANGUAGE sql STABLE AS $$ SELECT id, user_code, full_name FROM users WHERE is_active ORDER BY full_name; $$;

CREATE OR REPLACE FUNCTION sp_user_create(p_user_code text, p_full_name text, p_email text, p_password_hash text,
                                          p_role_id int, p_must_change boolean)
RETURNS uuid LANGUAGE sql AS $$
    INSERT INTO users (user_code, full_name, email, password_hash, role_id, must_change_password)
    VALUES (p_user_code, p_full_name, p_email::citext, p_password_hash, p_role_id, p_must_change)
    RETURNING id;
$$;

CREATE OR REPLACE FUNCTION sp_user_update(p_user_id uuid, p_user_code text, p_full_name text, p_email text,
                                          p_role_id int, p_is_active boolean)
RETURNS void LANGUAGE sql AS $$
    UPDATE users SET user_code = p_user_code, full_name = p_full_name, email = p_email::citext,
                     role_id = p_role_id, is_active = p_is_active, updated_at = now()
    WHERE id = p_user_id;
$$;

CREATE OR REPLACE FUNCTION sp_user_set_password(p_user_id uuid, p_password_hash text, p_must_change boolean)
RETURNS void LANGUAGE sql AS $$
    UPDATE users SET password_hash = p_password_hash, must_change_password = p_must_change, updated_at = now() WHERE id = p_user_id;
$$;

CREATE OR REPLACE FUNCTION sp_user_touch_login(p_user_id uuid)
RETURNS void LANGUAGE sql AS $$ UPDATE users SET last_login_at = now() WHERE id = p_user_id; $$;

CREATE OR REPLACE FUNCTION sp_user_count() RETURNS bigint LANGUAGE sql STABLE AS $$ SELECT count(*) FROM users; $$;

DROP FUNCTION IF EXISTS sp_role_list();
CREATE OR REPLACE FUNCTION sp_role_list()
RETURNS TABLE (id int, code text, name text, description text, is_system boolean, permissions jsonb, user_count bigint)
LANGUAGE sql STABLE AS $$
    SELECT r.id, r.code, r.name, r.description, r.is_system,
           coalesce((SELECT jsonb_agg(rp.permission_code) FROM role_permissions rp WHERE rp.role_id = r.id), '[]'::jsonb),
           (SELECT count(*) FROM users u WHERE u.role_id = r.id)
    FROM roles r ORDER BY r.id;
$$;

CREATE OR REPLACE FUNCTION sp_role_id_by_code(p_code text) RETURNS int LANGUAGE sql STABLE AS $$ SELECT id FROM roles WHERE code = p_code; $$;

CREATE OR REPLACE FUNCTION sp_permission_list()
RETURNS SETOF permissions LANGUAGE sql STABLE AS $$ SELECT * FROM permissions ORDER BY category, code; $$;

CREATE OR REPLACE FUNCTION sp_role_set_permissions(p_role_id int, p_permissions jsonb)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM role_permissions WHERE role_id = p_role_id;
    INSERT INTO role_permissions (role_id, permission_code)
    SELECT p_role_id, value FROM jsonb_array_elements_text(p_permissions);
END $$;

-- ================================================================ settings & secrets
CREATE OR REPLACE FUNCTION sp_setting_get(p_key text)
RETURNS jsonb LANGUAGE sql STABLE AS $$ SELECT value FROM app_settings WHERE key = p_key; $$;

CREATE OR REPLACE FUNCTION sp_setting_set(p_key text, p_value jsonb, p_user_id uuid)
RETURNS void LANGUAGE sql AS $$
    INSERT INTO app_settings (key, value, updated_by) VALUES (p_key, p_value, p_user_id)
    ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_by = excluded.updated_by, updated_at = now();
$$;

CREATE OR REPLACE FUNCTION sp_setting_seed(p_key text, p_value jsonb)
RETURNS void LANGUAGE sql AS $$
    INSERT INTO app_settings (key, value) VALUES (p_key, p_value) ON CONFLICT (key) DO NOTHING;
$$;

CREATE OR REPLACE FUNCTION sp_secret_get(p_name text)
RETURNS text LANGUAGE sql STABLE AS $$ SELECT ciphertext FROM app_secrets WHERE name = p_name; $$;

CREATE OR REPLACE FUNCTION sp_secret_set(p_name text, p_ciphertext text)
RETURNS void LANGUAGE sql AS $$
    INSERT INTO app_secrets (name, ciphertext) VALUES (p_name, p_ciphertext)
    ON CONFLICT (name) DO UPDATE SET ciphertext = excluded.ciphertext, updated_at = now();
$$;

-- ================================================================== mailboxes
CREATE OR REPLACE FUNCTION sp_mailbox_list()
RETURNS TABLE (id uuid, name text, provider text, email_address text, host text, port int, use_ssl boolean, username text,
               tenant_id text, client_id text, mail_folder text, has_secret boolean, assigned_user_id uuid, assigned_user text,
               poll_seconds int, is_enabled boolean, last_polled_at timestamptz, last_status text, last_error text)
LANGUAGE sql STABLE AS $$
    SELECT m.id, m.name, m.provider, m.email_address::text, m.host, m.port, m.use_ssl, m.username, m.tenant_id, m.client_id,
           m.mail_folder, m.secret_ciphertext IS NOT NULL, m.assigned_user_id, u.full_name, m.poll_seconds, m.is_enabled,
           m.last_polled_at, m.last_status, m.last_error
    FROM mailboxes m LEFT JOIN users u ON u.id = m.assigned_user_id ORDER BY m.name;
$$;

CREATE OR REPLACE FUNCTION sp_mailbox_get(p_id uuid)
RETURNS SETOF mailboxes LANGUAGE sql STABLE AS $$ SELECT * FROM mailboxes WHERE id = p_id; $$;

CREATE OR REPLACE FUNCTION sp_mailbox_due()
RETURNS SETOF mailboxes LANGUAGE sql STABLE AS $$
    SELECT * FROM mailboxes
    WHERE is_enabled AND (last_polled_at IS NULL OR last_polled_at + make_interval(secs => poll_seconds) <= now());
$$;

CREATE OR REPLACE FUNCTION sp_mailbox_save(p_id uuid, p_name text, p_provider text, p_email text, p_host text, p_port int,
    p_use_ssl boolean, p_username text, p_tenant_id text, p_client_id text, p_mail_folder text, p_secret text,
    p_assigned_user_id uuid, p_poll_seconds int, p_is_enabled boolean)
RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE v_id uuid := p_id;
BEGIN
    IF v_id IS NULL THEN
        INSERT INTO mailboxes (name, provider, email_address, host, port, use_ssl, username, tenant_id, client_id, mail_folder,
                               secret_ciphertext, assigned_user_id, poll_seconds, is_enabled)
        VALUES (p_name, p_provider, p_email::citext, p_host, p_port, p_use_ssl, p_username, p_tenant_id, p_client_id, p_mail_folder,
                p_secret, p_assigned_user_id, p_poll_seconds, p_is_enabled)
        RETURNING id INTO v_id;
    ELSE
        -- A null secret means "keep the stored one": the UI never receives it.
        UPDATE mailboxes SET name = p_name, provider = p_provider, email_address = p_email::citext, host = p_host, port = p_port,
               use_ssl = p_use_ssl, username = p_username, tenant_id = p_tenant_id, client_id = p_client_id, mail_folder = p_mail_folder,
               secret_ciphertext = coalesce(p_secret, secret_ciphertext), assigned_user_id = p_assigned_user_id,
               poll_seconds = p_poll_seconds, is_enabled = p_is_enabled
        WHERE id = v_id;
    END IF;
    RETURN v_id;
END $$;

CREATE OR REPLACE FUNCTION sp_mailbox_delete(p_id uuid)
RETURNS void LANGUAGE sql AS $$ DELETE FROM mailboxes WHERE id = p_id; $$;

CREATE OR REPLACE FUNCTION sp_mailbox_status(p_id uuid, p_status text, p_error text)
RETURNS void LANGUAGE sql AS $$
    UPDATE mailboxes SET last_polled_at = now(), last_status = p_status, last_error = p_error WHERE id = p_id;
$$;

-- ============================================================== intake folders
CREATE OR REPLACE FUNCTION sp_folder_list()
RETURNS TABLE (id uuid, name text, path text, username text, has_secret boolean, post_action text, poll_seconds int,
               is_enabled boolean, last_polled_at timestamptz, last_status text, last_error text)
LANGUAGE sql STABLE AS $$
    SELECT id, name, path, username, secret_ciphertext IS NOT NULL, post_action, poll_seconds, is_enabled,
           last_polled_at, last_status, last_error
    FROM intake_folders ORDER BY name;
$$;

CREATE OR REPLACE FUNCTION sp_folder_get(p_id uuid)
RETURNS SETOF intake_folders LANGUAGE sql STABLE AS $$ SELECT * FROM intake_folders WHERE id = p_id; $$;

CREATE OR REPLACE FUNCTION sp_folder_due()
RETURNS SETOF intake_folders LANGUAGE sql STABLE AS $$
    SELECT * FROM intake_folders
    WHERE is_enabled AND (last_polled_at IS NULL OR last_polled_at + make_interval(secs => poll_seconds) <= now());
$$;

CREATE OR REPLACE FUNCTION sp_folder_save(p_id uuid, p_name text, p_path text, p_username text, p_secret text,
                                          p_post_action text, p_poll_seconds int, p_is_enabled boolean)
RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE v_id uuid := p_id;
BEGIN
    IF v_id IS NULL THEN
        INSERT INTO intake_folders (name, path, username, secret_ciphertext, post_action, poll_seconds, is_enabled)
        VALUES (p_name, p_path, p_username, p_secret, p_post_action, p_poll_seconds, p_is_enabled)
        RETURNING id INTO v_id;
    ELSE
        UPDATE intake_folders SET name = p_name, path = p_path, username = p_username,
               secret_ciphertext = coalesce(p_secret, secret_ciphertext), post_action = p_post_action,
               poll_seconds = p_poll_seconds, is_enabled = p_is_enabled
        WHERE id = v_id;
    END IF;
    RETURN v_id;
END $$;

CREATE OR REPLACE FUNCTION sp_folder_delete(p_id uuid)
RETURNS void LANGUAGE sql AS $$ DELETE FROM intake_folders WHERE id = p_id; $$;

CREATE OR REPLACE FUNCTION sp_folder_status(p_id uuid, p_status text, p_error text)
RETURNS void LANGUAGE sql AS $$
    UPDATE intake_folders SET last_polled_at = now(), last_status = p_status, last_error = p_error WHERE id = p_id;
$$;

-- ======================================================================= intake
CREATE OR REPLACE FUNCTION sp_intake_event_add(p_source_type text, p_source_id uuid, p_source_name text, p_message_ref text,
    p_file_name text, p_sender text, p_subject text, p_outcome text, p_reason text)
RETURNS void LANGUAGE sql AS $$
    INSERT INTO intake_events (source_type, source_id, source_name, message_ref, file_name, sender, subject, outcome, reason)
    VALUES (p_source_type, p_source_id, p_source_name, p_message_ref, p_file_name, p_sender, p_subject, p_outcome, p_reason);
$$;

CREATE OR REPLACE FUNCTION sp_intake_message_seen(p_source_id uuid, p_message_ref text)
RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (SELECT 1 FROM intake_events WHERE source_id = p_source_id AND message_ref = p_message_ref)
        OR EXISTS (SELECT 1 FROM intake_read_mail WHERE source_id = p_source_id AND message_ref = p_message_ref);
$$;

CREATE OR REPLACE FUNCTION sp_intake_event_list(p_outcome text, p_page int, p_size int)
RETURNS TABLE (id bigint, source_type text, source_name text, file_name text, sender text, subject text, outcome text,
               reason text, created_at timestamptz, total bigint)
LANGUAGE sql STABLE AS $$
    SELECT id, source_type, source_name, file_name, sender, subject, outcome, reason, created_at, count(*) OVER ()
    FROM intake_events WHERE p_outcome IS NULL OR outcome = p_outcome
    ORDER BY created_at DESC LIMIT p_size OFFSET (p_page - 1) * p_size;
$$;

CREATE OR REPLACE FUNCTION sp_document_is_duplicate(p_sha256 text, p_order_no text)
RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT EXISTS (SELECT 1 FROM documents WHERE sha256 = p_sha256 AND order_no IS NOT DISTINCT FROM p_order_no);
$$;

CREATE OR REPLACE FUNCTION sp_order_ensure(p_order_no text)
RETURNS void LANGUAGE sql AS $$
    INSERT INTO orders (order_no) VALUES (p_order_no) ON CONFLICT (order_no) DO NOTHING;
$$;

CREATE OR REPLACE FUNCTION sp_document_create(p_order_no text, p_owner_user_id uuid, p_source_type text, p_source_id uuid,
    p_source_ref text, p_sender text, p_receiver text, p_original_name text, p_document_name text, p_temp_path text,
    p_sha256 text, p_size_bytes bigint, p_page_count int)
RETURNS uuid LANGUAGE plpgsql AS $$
DECLARE v_id uuid;
BEGIN
    IF p_order_no IS NOT NULL THEN
        PERFORM sp_order_ensure(p_order_no);
    END IF;
    INSERT INTO documents (order_no, owner_user_id, source_type, source_id, source_ref, sender, receiver, original_name,
                           document_name, temp_path, sha256, size_bytes, page_count)
    VALUES (p_order_no, p_owner_user_id, p_source_type, p_source_id, p_source_ref, p_sender, p_receiver, p_original_name,
            p_document_name, p_temp_path, p_sha256, p_size_bytes, p_page_count)
    RETURNING id INTO v_id;
    RETURN v_id;
END $$;

-- Retired: an email's documents no longer share an order number.
DROP FUNCTION IF EXISTS sp_email_documents_release(uuid, text);
DROP FUNCTION IF EXISTS sp_document_email_order(uuid);
DROP FUNCTION IF EXISTS sp_document_adopt_order(uuid, text);

CREATE OR REPLACE FUNCTION sp_document_set_order(p_id uuid, p_order_no text)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    PERFORM sp_order_ensure(p_order_no);
    UPDATE documents SET order_no = p_order_no, updated_at = now() WHERE id = p_id;
END $$;

CREATE OR REPLACE FUNCTION sp_document_delete(p_id uuid)
RETURNS void LANGUAGE sql AS $$ DELETE FROM documents WHERE id = p_id; $$;

-- The original email, kept so a user can read it from the document.
CREATE OR REPLACE FUNCTION sp_email_message_save(p_source_id uuid, p_message_ref text, p_subject text, p_sender text, p_recipients jsonb,
    p_sent_at timestamptz, p_body text, p_attachment_names jsonb)
RETURNS void LANGUAGE sql AS $$
    INSERT INTO email_messages (source_id, message_ref, subject, sender, recipients, sent_at, body, attachment_names)
    VALUES (p_source_id, p_message_ref, p_subject, p_sender, p_recipients, p_sent_at, p_body, p_attachment_names)
    ON CONFLICT (source_id, message_ref) DO NOTHING;
$$;

CREATE OR REPLACE FUNCTION sp_document_email(p_id uuid)
RETURNS SETOF email_messages LANGUAGE sql STABLE AS $$
    SELECT e.* FROM documents d JOIN email_messages e ON e.source_id = d.source_id AND e.message_ref = d.source_ref
    WHERE d.id = p_id AND d.source_type = 'EMAIL';
$$;

-- ================================================================== pipeline queue
-- SKIP LOCKED lets several workers share the queue without double-processing.
CREATE OR REPLACE FUNCTION sp_document_claim(p_stages jsonb, p_lock_minutes int, p_max_attempts int)
RETURNS SETOF documents LANGUAGE plpgsql AS $$
DECLARE v_id uuid;
BEGIN
    SELECT d.id INTO v_id FROM documents d
    WHERE d.pipeline_stage IN (SELECT value FROM jsonb_array_elements_text(p_stages))
      AND d.attempts < p_max_attempts
      AND (d.locked_at IS NULL OR d.locked_at < now() - make_interval(mins => p_lock_minutes))
    ORDER BY d.received_at
    FOR UPDATE OF d SKIP LOCKED LIMIT 1;

    IF v_id IS NULL THEN RETURN; END IF;
    RETURN QUERY UPDATE documents SET locked_at = now(), attempts = attempts + 1 WHERE id = v_id RETURNING *;
END $$;

CREATE OR REPLACE FUNCTION sp_document_get(p_id uuid)
RETURNS SETOF documents LANGUAGE sql STABLE AS $$ SELECT * FROM documents WHERE id = p_id; $$;

CREATE OR REPLACE FUNCTION sp_document_advance(p_id uuid, p_stage text)
RETURNS void LANGUAGE sql AS $$
    UPDATE documents SET pipeline_stage = p_stage, locked_at = NULL, attempts = 0, last_error = NULL, updated_at = now() WHERE id = p_id;
$$;

CREATE OR REPLACE FUNCTION sp_document_release_with_error(p_id uuid, p_error text, p_terminal boolean)
RETURNS void LANGUAGE sql AS $$
    UPDATE documents SET locked_at = NULL, last_error = p_error, updated_at = now(),
           pipeline_stage = CASE WHEN p_terminal THEN 'FAILED' ELSE pipeline_stage END,
           ocr_status = CASE WHEN p_terminal AND ocr_status IN ('PENDING', 'PROCESSING') THEN 'FAILED' ELSE ocr_status END
    WHERE id = p_id;
$$;

CREATE OR REPLACE FUNCTION sp_document_reset(p_id uuid)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM document_questions WHERE document_id = p_id;
    DELETE FROM validation_issues WHERE document_id = p_id;
    DELETE FROM job_lsbud_asset_owner WHERE document_id = p_id;
    UPDATE documents SET pipeline_stage = 'RECEIVED', ocr_status = 'PENDING', validation_status = 'PENDING',
           confirmation_status = 'PENDING', upload_status = 'NOT_READY', htp_required = NULL, attempts = 0,
           last_error = NULL, locked_at = NULL, updated_at = now()
    WHERE id = p_id;
END $$;

CREATE OR REPLACE FUNCTION sp_document_set_classification(p_id uuid, p_doc_type text, p_confidence double precision, p_method text)
RETURNS void LANGUAGE sql AS $$
    UPDATE documents SET doc_type = p_doc_type, classification_confidence = p_confidence, classification_method = p_method, updated_at = now()
    WHERE id = p_id;
$$;

CREATE OR REPLACE FUNCTION sp_document_set_ocr_status(p_id uuid, p_status text)
RETURNS void LANGUAGE sql AS $$ UPDATE documents SET ocr_status = p_status, updated_at = now() WHERE id = p_id; $$;

CREATE OR REPLACE FUNCTION sp_document_set_analysis(p_id uuid, p_order_no text, p_asset_owner text, p_owner_is_new boolean,
    p_date_requested date, p_scheme_ref text, p_extracted jsonb, p_page_map jsonb, p_ocr_status text, p_page_count int, p_owner_user_id uuid)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    IF p_order_no IS NOT NULL THEN
        PERFORM sp_order_ensure(p_order_no);
    END IF;
    UPDATE documents SET order_no = coalesce(order_no, p_order_no), asset_owner = p_asset_owner, asset_owner_is_new = p_owner_is_new,
           date_requested = p_date_requested, scheme_ref = p_scheme_ref, extracted = p_extracted, page_map = p_page_map,
           ocr_status = p_ocr_status, page_count = coalesce(p_page_count, page_count),
           owner_user_id = coalesce(owner_user_id, p_owner_user_id), updated_at = now()
    WHERE id = p_id;
END $$;

CREATE OR REPLACE FUNCTION sp_document_set_path(p_id uuid, p_temp_path text)
RETURNS void LANGUAGE sql AS $$ UPDATE documents SET temp_path = p_temp_path, updated_at = now() WHERE id = p_id; $$;

-- A reviewer's manual correction of extracted fields.
CREATE OR REPLACE FUNCTION sp_document_update_fields(p_id uuid, p_asset_owner text, p_date_requested date, p_scheme_ref text, p_order_no text)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    IF p_order_no IS NOT NULL THEN
        PERFORM sp_order_ensure(p_order_no);
    END IF;
    UPDATE documents SET asset_owner = p_asset_owner, date_requested = p_date_requested, scheme_ref = p_scheme_ref,
           order_no = coalesce(p_order_no, order_no), pipeline_stage = 'ANALYZED', locked_at = NULL, attempts = 0, last_error = NULL, updated_at = now()
    WHERE id = p_id;
END $$;

-- A user gives an order number to a document that has none, then validation runs again.
-- A document that never finished analysis starts over instead.
CREATE OR REPLACE FUNCTION sp_document_assign_order(p_id uuid, p_order_no text, p_owner_user_id uuid)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    PERFORM sp_order_ensure(p_order_no);
    UPDATE job_lsbud_asset_owner SET order_no = p_order_no WHERE document_id = p_id;
    UPDATE documents SET order_no = p_order_no, owner_user_id = p_owner_user_id, order_assigned = true,
           pipeline_stage = CASE WHEN doc_type IS NOT NULL AND ocr_status IN ('COMPLETED', 'NOT_REQUIRED') THEN 'ANALYZED' ELSE 'RECEIVED' END,
           locked_at = NULL, attempts = 0, last_error = NULL, updated_at = now()
    WHERE id = p_id;
END $$;

CREATE OR REPLACE FUNCTION sp_order_set_enquiry(p_order_no text, p_lsbud_ref text, p_start date, p_end date, p_enquiry timestamp, p_site text)
RETURNS void LANGUAGE sql AS $$
    UPDATE orders SET lsbud_ref = coalesce(p_lsbud_ref, lsbud_ref), start_date = coalesce(p_start, start_date),
           end_date = coalesce(p_end, end_date), date_of_enquiry = coalesce(p_enquiry, date_of_enquiry),
           site_location = coalesce(p_site, site_location), updated_at = now()
    WHERE order_no = p_order_no;
$$;

CREATE OR REPLACE FUNCTION sp_job_lsbud_owner_replace(p_document_id uuid, p_order_no text, p_rows jsonb)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM job_lsbud_asset_owner WHERE document_id = p_document_id;
    INSERT INTO job_lsbud_asset_owner (document_id, order_no, asset_owner, asset_type, phone_email, emergency_only, status)
    SELECT p_document_id, p_order_no, r->>'asset_owner', r->>'asset_type', r->>'phone_email', r->>'emergency_only', r->>'status'
    FROM jsonb_array_elements(p_rows) r;
END $$;

CREATE OR REPLACE FUNCTION sp_job_lsbud_owner_list(p_order_no text)
RETURNS SETOF job_lsbud_asset_owner LANGUAGE sql STABLE AS $$
    SELECT * FROM job_lsbud_asset_owner WHERE order_no = p_order_no ORDER BY id;
$$;

-- =================================================================== questions
CREATE OR REPLACE FUNCTION sp_question_def_list(p_doc_type text, p_active_only boolean)
RETURNS SETOF question_definitions LANGUAGE sql STABLE AS $$
    SELECT * FROM question_definitions
    WHERE (p_doc_type IS NULL OR doc_type = p_doc_type) AND (NOT p_active_only OR is_active)
    ORDER BY doc_type, sort_order;
$$;

CREATE OR REPLACE FUNCTION sp_question_def_save(p_id int, p_doc_type text, p_question_key text, p_question text, p_guidance text,
    p_signals jsonb, p_needs_vision boolean, p_triggers_htp boolean, p_sort_order int, p_is_active boolean)
RETURNS int LANGUAGE plpgsql AS $$
DECLARE v_id int := p_id;
BEGIN
    IF v_id IS NULL THEN
        INSERT INTO question_definitions (doc_type, question_key, question, guidance, signals, needs_vision, triggers_htp, sort_order, is_active)
        VALUES (p_doc_type, p_question_key, p_question, p_guidance, p_signals, p_needs_vision, p_triggers_htp, p_sort_order, p_is_active)
        RETURNING id INTO v_id;
    ELSE
        UPDATE question_definitions SET doc_type = p_doc_type, question_key = p_question_key, question = p_question, guidance = p_guidance,
               signals = p_signals, needs_vision = p_needs_vision, triggers_htp = p_triggers_htp, sort_order = p_sort_order, is_active = p_is_active
        WHERE id = v_id;
    END IF;
    RETURN v_id;
END $$;

CREATE OR REPLACE FUNCTION sp_question_def_set_active(p_id int, p_is_active boolean)
RETURNS void LANGUAGE sql AS $$ UPDATE question_definitions SET is_active = p_is_active WHERE id = p_id; $$;

-- Documents keep their own copy of each question, so deleting one never changes history.
CREATE OR REPLACE FUNCTION sp_question_def_delete(p_id int)
RETURNS void LANGUAGE sql AS $$ DELETE FROM question_definitions WHERE id = p_id; $$;

CREATE OR REPLACE FUNCTION sp_document_questions_replace(p_document_id uuid, p_rows jsonb)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM document_questions WHERE document_id = p_document_id;
    INSERT INTO document_questions (document_id, question_key, question, scan_answer, confidence, source, reason, evidence, triggers_htp, sort_order)
    SELECT p_document_id, r->>'question_key', r->>'question', r->>'scan_answer', (r->>'confidence')::numeric, r->>'source',
           r->>'reason', coalesce(r->'evidence', '[]'::jsonb), (r->>'triggers_htp')::boolean, (r->>'sort_order')::int
    FROM jsonb_array_elements(p_rows) r;
END $$;

CREATE OR REPLACE FUNCTION sp_document_questions_list(p_document_id uuid)
RETURNS SETOF document_questions LANGUAGE sql STABLE AS $$
    SELECT * FROM document_questions WHERE document_id = p_document_id ORDER BY sort_order;
$$;

-- Recomputes HTP from whichever answers are authoritative now.
CREATE OR REPLACE FUNCTION sp_document_recompute_htp(p_document_id uuid)
RETURNS boolean LANGUAGE plpgsql AS $$
DECLARE v_htp boolean; v_any boolean;
BEGIN
    SELECT count(*) > 0, coalesce(bool_or(triggers_htp AND coalesce(final_answer, scan_answer) <> 'No'), false)
    INTO v_any, v_htp FROM document_questions WHERE document_id = p_document_id;
    UPDATE documents SET htp_required = CASE WHEN v_any THEN v_htp ELSE NULL END, updated_at = now() WHERE id = p_document_id;
    RETURN CASE WHEN v_any THEN v_htp ELSE NULL END;
END $$;

-- Records one reviewer decision. Stores a training example when the scan was wrong,
-- and promotes the document to READY once every question has been reviewed.
CREATE OR REPLACE FUNCTION sp_document_question_confirm(p_document_id uuid, p_question_key text, p_is_correct boolean,
    p_correct_answer text, p_comment text, p_page int, p_user_id uuid)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE v_q document_questions; v_d documents; v_final text; v_open int;
BEGIN
    SELECT * INTO v_q FROM document_questions WHERE document_id = p_document_id AND question_key = p_question_key FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'Question not found' USING ERRCODE = 'P0002'; END IF;
    SELECT * INTO v_d FROM documents WHERE id = p_document_id;

    IF p_is_correct THEN
        v_final := CASE WHEN v_q.scan_answer = 'Unknown' THEN p_correct_answer ELSE v_q.scan_answer END;
    ELSE
        v_final := p_correct_answer;
    END IF;
    IF v_final IS NULL THEN RAISE EXCEPTION 'An answer is required' USING ERRCODE = '22023'; END IF;

    UPDATE document_questions SET user_decision = CASE WHEN p_is_correct THEN 'CORRECT' ELSE 'INCORRECT' END, final_answer = v_final,
           user_comment = p_comment, location_page = p_page, confirmed_by = p_user_id, confirmed_at = now()
    WHERE id = v_q.id;

    DELETE FROM agent_feedback WHERE document_id = p_document_id AND question_key = p_question_key;
    IF NOT p_is_correct THEN
        INSERT INTO agent_feedback (document_id, doc_type, question_key, asset_owner, scan_answer, correct_answer, comment, page, created_by)
        VALUES (p_document_id, v_d.doc_type, p_question_key, v_d.asset_owner, v_q.scan_answer, v_final, p_comment, p_page, p_user_id);
    END IF;

    PERFORM sp_document_recompute_htp(p_document_id);
    SELECT count(*) INTO v_open FROM document_questions WHERE document_id = p_document_id AND user_decision IS NULL;
    UPDATE documents SET confirmation_status = CASE WHEN v_open = 0 THEN 'CONFIRMED' ELSE 'PENDING' END,
           upload_status = CASE WHEN upload_status = 'UPLOADED' THEN upload_status
                                WHEN v_open = 0 AND validation_status <> 'FAILED' THEN 'READY'
                                ELSE 'NOT_READY' END,
           updated_at = now()
    WHERE id = p_document_id;
END $$;

CREATE OR REPLACE FUNCTION sp_feedback_recent(p_question_key text, p_asset_owner text, p_limit int)
RETURNS SETOF agent_feedback LANGUAGE sql STABLE AS $$
    SELECT * FROM agent_feedback WHERE question_key = p_question_key
    ORDER BY (asset_owner IS NOT DISTINCT FROM p_asset_owner) DESC, created_at DESC LIMIT p_limit;
$$;

-- ================================================================== asset owners
CREATE OR REPLACE FUNCTION _asset_owner_table(p_doc_type text)
RETURNS text LANGUAGE plpgsql IMMUTABLE AS $$
BEGIN
    RETURN CASE upper(p_doc_type)
        WHEN 'LSBUD' THEN 'meta_asset_owner_lsbud'
        WHEN 'GAS' THEN 'meta_asset_owner_gas'
        WHEN 'ELECTRIC' THEN 'meta_asset_owner_electric'
        WHEN 'WATER' THEN 'meta_asset_owner_water'
    END;
END $$;

CREATE OR REPLACE FUNCTION sp_asset_owner_list(p_doc_type text)
RETURNS TABLE (id int, name text, aliases jsonb, asset_type text, source text, is_active boolean, created_at timestamptz)
LANGUAGE plpgsql STABLE AS $$
DECLARE v_table text := _asset_owner_table(p_doc_type);
BEGIN
    IF v_table IS NULL THEN RAISE EXCEPTION 'Unknown document type %', p_doc_type USING ERRCODE = '22023'; END IF;
    RETURN QUERY EXECUTE format('SELECT id, name, aliases, asset_type, source, is_active, created_at FROM %I ORDER BY name', v_table);
END $$;

CREATE OR REPLACE FUNCTION sp_asset_owner_save(p_doc_type text, p_id int, p_name text, p_aliases jsonb, p_asset_type text, p_is_active boolean)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE v_table text := _asset_owner_table(p_doc_type);
BEGIN
    IF v_table IS NULL THEN RAISE EXCEPTION 'Unknown document type %', p_doc_type USING ERRCODE = '22023'; END IF;
    IF p_id IS NULL THEN
        EXECUTE format('INSERT INTO %I (name, aliases, asset_type, source, is_active) VALUES ($1, $2, $3, ''ADMIN'', $4)', v_table)
        USING p_name, p_aliases, p_asset_type, p_is_active;
    ELSE
        EXECUTE format('UPDATE %I SET name = $1, aliases = $2, asset_type = $3, is_active = $4 WHERE id = $5', v_table)
        USING p_name, p_aliases, p_asset_type, p_is_active, p_id;
    END IF;
END $$;

-- Agents call this for an owner they have not seen. Returns true when inserted.
CREATE OR REPLACE FUNCTION sp_asset_owner_learn(p_doc_type text, p_name text, p_asset_type text)
RETURNS boolean LANGUAGE plpgsql AS $$
DECLARE v_table text := _asset_owner_table(p_doc_type); v_rows int;
BEGIN
    IF v_table IS NULL THEN RAISE EXCEPTION 'Unknown document type %', p_doc_type USING ERRCODE = '22023'; END IF;
    EXECUTE format('INSERT INTO %I (name, asset_type, source) VALUES ($1, $2, ''AGENT'') ON CONFLICT (name) DO NOTHING', v_table)
    USING p_name, p_asset_type;
    GET DIAGNOSTICS v_rows = ROW_COUNT;
    RETURN v_rows > 0;
END $$;

-- ================================================================== agent logging
CREATE OR REPLACE FUNCTION sp_agent_run_start(p_document_id uuid, p_agent text)
RETURNS bigint LANGUAGE sql AS $$
    INSERT INTO agent_runs (document_id, agent) VALUES (p_document_id, p_agent) RETURNING id;
$$;

CREATE OR REPLACE FUNCTION sp_agent_run_finish(p_run_id bigint, p_status text, p_summary text, p_detail jsonb, p_tool_calls int, p_llm_tokens int)
RETURNS void LANGUAGE sql AS $$
    UPDATE agent_runs SET status = p_status, summary = p_summary, detail = p_detail, tool_calls = p_tool_calls, llm_tokens = p_llm_tokens, finished_at = now()
    WHERE id = p_run_id;
$$;

CREATE OR REPLACE FUNCTION sp_agent_run_progress(p_run_id bigint, p_action text, p_tool text, p_tool_calls int)
RETURNS void LANGUAGE sql AS $$ UPDATE agent_runs SET action = p_action, tool = p_tool, tool_calls = p_tool_calls WHERE id = p_run_id; $$;

-- A mailbox or folder check that found nothing is not worth keeping.
CREATE OR REPLACE FUNCTION sp_agent_run_discard(p_run_id bigint)
RETURNS void LANGUAGE sql AS $$ DELETE FROM agent_runs WHERE id = p_run_id; $$;

CREATE OR REPLACE FUNCTION sp_agent_run_list(p_document_id uuid)
RETURNS SETOF agent_runs LANGUAGE sql STABLE AS $$
    SELECT * FROM agent_runs WHERE document_id = p_document_id ORDER BY started_at, id;
$$;

CREATE OR REPLACE FUNCTION sp_validation_replace(p_document_id uuid, p_rows jsonb, p_status text, p_confirmation text, p_upload text)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
    DELETE FROM validation_issues WHERE document_id = p_document_id;
    INSERT INTO validation_issues (document_id, rule, severity, message)
    SELECT p_document_id, r->>'rule', r->>'severity', r->>'message' FROM jsonb_array_elements(p_rows) r;
    UPDATE documents SET validation_status = p_status, confirmation_status = p_confirmation, upload_status = p_upload, updated_at = now()
    WHERE id = p_document_id;
END $$;

CREATE OR REPLACE FUNCTION sp_validation_list(p_document_id uuid)
RETURNS SETOF validation_issues LANGUAGE sql STABLE AS $$
    SELECT * FROM validation_issues WHERE document_id = p_document_id ORDER BY id;
$$;

-- ================================================================== read models
DROP FUNCTION IF EXISTS sp_dashboard_counts(uuid);
CREATE OR REPLACE FUNCTION sp_dashboard_counts(p_user_id uuid)
RETURNS TABLE (total_orders bigint, documents_received bigint, awaiting_validation bigint, ready_for_upload bigint,
               successfully_uploaded bigint, failed_exceptions bigint, needs_order_number bigint)
LANGUAGE sql STABLE AS $$
    SELECT count(DISTINCT order_no),
           count(*),
           count(*) FILTER (WHERE confirmation_status = 'PENDING' AND validation_status <> 'PENDING' AND pipeline_stage = 'DONE'),
           count(*) FILTER (WHERE upload_status = 'READY'),
           count(*) FILTER (WHERE upload_status = 'UPLOADED'),
           count(*) FILTER (WHERE pipeline_stage = 'FAILED' OR upload_status = 'FAILED' OR validation_status = 'FAILED'),
           count(*) FILTER (WHERE order_no IS NULL AND pipeline_stage IN ('DONE', 'FAILED'))
    FROM documents WHERE p_user_id IS NULL OR owner_user_id = p_user_id;
$$;

DROP FUNCTION IF EXISTS sp_dashboard_grid(uuid, text, text, int, int);
CREATE OR REPLACE FUNCTION sp_dashboard_grid(p_user_id uuid, p_search text, p_doc_type text, p_missing_order boolean, p_page int, p_size int)
RETURNS TABLE (id uuid, order_no text, doc_type text, document_name text, asset_owner text, date_requested date, sender text, receiver text,
               ocr_status text, validation_status text, confirmation_status text, upload_status text, pipeline_stage text,
               htp_required boolean, received_at timestamptz, source_type text, owner_user_id uuid, total bigint)
LANGUAGE sql STABLE AS $$
    SELECT d.id, d.order_no, d.doc_type, coalesce(d.document_name, d.original_name),
           CASE WHEN d.doc_type = 'LSBUD'
                THEN (SELECT string_agg(j.asset_owner, ', ' ORDER BY j.id) FROM job_lsbud_asset_owner j WHERE j.document_id = d.id)
                ELSE d.asset_owner END,
           coalesce(d.date_requested, (d.extracted->>'date_of_enquiry_date')::date), d.sender, d.receiver, d.ocr_status,
           d.validation_status, d.confirmation_status, d.upload_status, d.pipeline_stage, d.htp_required, d.received_at, d.source_type, d.owner_user_id, count(*) OVER ()
    FROM documents d
    WHERE (p_user_id IS NULL OR d.owner_user_id = p_user_id)
      AND (p_doc_type IS NULL OR d.doc_type = p_doc_type)
      AND (NOT p_missing_order OR (d.order_no IS NULL AND d.pipeline_stage IN ('DONE', 'FAILED')))
      AND (p_search IS NULL OR d.order_no ILIKE '%' || p_search || '%' OR d.asset_owner ILIKE '%' || p_search || '%'
           OR d.sender ILIKE '%' || p_search || '%' OR d.original_name ILIKE '%' || p_search || '%')
    ORDER BY d.received_at DESC, d.id
    LIMIT p_size OFFSET (p_page - 1) * p_size;
$$;

CREATE OR REPLACE FUNCTION _order_overall_status(p_failed bigint, p_processing bigint, p_awaiting bigint, p_ready bigint, p_uploaded bigint, p_total bigint)
RETURNS text LANGUAGE sql IMMUTABLE AS $$
    SELECT CASE
        WHEN p_failed > 0 THEN 'Exception'
        WHEN p_processing > 0 THEN 'Processing'
        WHEN p_awaiting > 0 THEN 'Awaiting Validation'
        WHEN p_ready > 0 THEN 'Ready for Upload'
        WHEN p_uploaded = p_total AND p_total > 0 THEN 'Uploaded'
        ELSE 'Received' END;
$$;

CREATE OR REPLACE FUNCTION sp_order_list(p_user_id uuid, p_search text, p_page int, p_size int)
RETURNS TABLE (order_no text, received_at timestamptz, lsbud bigint, gas bigint, electric bigint, water bigint, other bigint,
               documents bigint, ready bigint, overall_status text, total bigint)
LANGUAGE sql STABLE AS $$
    WITH scoped AS (
        SELECT * FROM documents d
        WHERE d.order_no IS NOT NULL AND (p_user_id IS NULL OR d.owner_user_id = p_user_id)
          AND (p_search IS NULL OR d.order_no ILIKE '%' || p_search || '%')
    ), grouped AS (
        SELECT s.order_no, min(s.received_at) AS received_at,
               count(*) FILTER (WHERE s.doc_type = 'LSBUD') AS lsbud,
               count(*) FILTER (WHERE s.doc_type = 'GAS') AS gas,
               count(*) FILTER (WHERE s.doc_type = 'ELECTRIC') AS electric,
               count(*) FILTER (WHERE s.doc_type = 'WATER') AS water,
               count(*) FILTER (WHERE s.doc_type = 'OTHER') AS other,
               count(*) AS documents,
               count(*) FILTER (WHERE s.upload_status = 'READY') AS ready,
               count(*) FILTER (WHERE s.pipeline_stage = 'FAILED' OR s.upload_status = 'FAILED' OR s.validation_status = 'FAILED') AS failed,
               count(*) FILTER (WHERE s.pipeline_stage NOT IN ('DONE', 'FAILED')) AS processing,
               count(*) FILTER (WHERE s.confirmation_status = 'PENDING' AND s.pipeline_stage = 'DONE') AS awaiting,
               count(*) FILTER (WHERE s.upload_status = 'UPLOADED') AS uploaded
        FROM scoped s GROUP BY s.order_no
    )
    SELECT g.order_no, g.received_at, g.lsbud, g.gas, g.electric, g.water, g.other, g.documents, g.ready,
           _order_overall_status(g.failed, g.processing, g.awaiting, g.ready, g.uploaded, g.documents), count(*) OVER ()
    FROM grouped g ORDER BY g.received_at DESC, g.order_no
    LIMIT p_size OFFSET (p_page - 1) * p_size;
$$;

CREATE OR REPLACE FUNCTION sp_order_get(p_order_no text)
RETURNS SETOF orders LANGUAGE sql STABLE AS $$ SELECT * FROM orders WHERE order_no = p_order_no; $$;

CREATE OR REPLACE FUNCTION sp_order_documents(p_order_no text, p_user_id uuid)
RETURNS SETOF documents LANGUAGE sql STABLE AS $$
    SELECT * FROM documents WHERE order_no = p_order_no AND (p_user_id IS NULL OR owner_user_id = p_user_id)
    ORDER BY CASE doc_type WHEN 'LSBUD' THEN 1 WHEN 'GAS' THEN 2 WHEN 'ELECTRIC' THEN 3 WHEN 'WATER' THEN 4 ELSE 5 END, received_at;
$$;

CREATE OR REPLACE FUNCTION sp_order_agent_runs(p_order_no text, p_user_id uuid)
RETURNS TABLE (id bigint, document_id uuid, document_name text, agent text, status text, summary text, tool_calls int,
               llm_tokens int, started_at timestamptz, finished_at timestamptz)
LANGUAGE sql STABLE AS $$
    SELECT r.id, r.document_id, coalesce(d.document_name, d.original_name), r.agent, r.status, r.summary, r.tool_calls, r.llm_tokens, r.started_at, r.finished_at
    FROM agent_runs r JOIN documents d ON d.id = r.document_id
    WHERE d.order_no = p_order_no AND (p_user_id IS NULL OR d.owner_user_id = p_user_id)
    ORDER BY r.started_at DESC, r.id DESC LIMIT 200;
$$;

CREATE OR REPLACE FUNCTION sp_order_validation_issues(p_order_no text, p_user_id uuid)
RETURNS TABLE (id bigint, document_id uuid, document_name text, rule text, severity text, message text, created_at timestamptz)
LANGUAGE sql STABLE AS $$
    SELECT v.id, v.document_id, coalesce(d.document_name, d.original_name), v.rule, v.severity, v.message, v.created_at
    FROM validation_issues v JOIN documents d ON d.id = v.document_id
    WHERE d.order_no = p_order_no AND (p_user_id IS NULL OR d.owner_user_id = p_user_id)
    ORDER BY v.id;
$$;

-- =================================================================== live monitor
CREATE OR REPLACE FUNCTION sp_monitor_worker_age()
RETURNS int LANGUAGE sql STABLE AS $$
    SELECT extract(epoch FROM now() - updated_at)::int FROM app_settings WHERE key = 'worker_heartbeat';
$$;

CREATE OR REPLACE FUNCTION sp_monitor_counts(p_user_id uuid)
RETURNS TABLE (received_today bigint, at_classifier bigint, at_analyst bigint, at_validator bigint, in_review bigint, at_publisher bigint,
               needs_order_number bigint, uploaded_today bigint)
LANGUAGE sql STABLE AS $$
    SELECT count(*) FILTER (WHERE received_at >= date_trunc('day', now())),
           count(*) FILTER (WHERE pipeline_stage = 'RECEIVED'),
           count(*) FILTER (WHERE pipeline_stage = 'CLASSIFIED'),
           count(*) FILTER (WHERE pipeline_stage = 'ANALYZED'),
           count(*) FILTER (WHERE confirmation_status = 'PENDING' AND validation_status <> 'PENDING' AND pipeline_stage = 'DONE'),
           count(*) FILTER (WHERE upload_status IN ('QUEUED', 'UPLOADING')),
           count(*) FILTER (WHERE order_no IS NULL AND pipeline_stage IN ('DONE', 'FAILED')),
           count(*) FILTER (WHERE upload_status = 'UPLOADED' AND uploaded_at >= date_trunc('day', now()))
    FROM documents WHERE p_user_id IS NULL OR owner_user_id = p_user_id;
$$;

-- A run left unfinished by a crashed worker stops counting as live after 30 minutes.
CREATE OR REPLACE FUNCTION sp_monitor_agents(p_user_id uuid)
RETURNS TABLE (agent text, running bigint, done_today bigint, failed_today bigint, tool_calls_today bigint, tokens_today bigint)
LANGUAGE sql STABLE AS $$
    SELECT r.agent,
           count(*) FILTER (WHERE r.finished_at IS NULL AND r.started_at > now() - interval '30 minutes'),
           count(*) FILTER (WHERE r.document_id IS NOT NULL AND r.status = 'SUCCESS'),
           count(*) FILTER (WHERE r.document_id IS NOT NULL AND r.status = 'FAILED'),
           coalesce(sum(r.tool_calls), 0)::bigint, coalesce(sum(r.llm_tokens), 0)::bigint
    FROM agent_runs r LEFT JOIN documents d ON d.id = r.document_id
    WHERE r.started_at >= date_trunc('day', now())
      AND (p_user_id IS NULL OR r.document_id IS NULL OR d.owner_user_id = p_user_id)
    GROUP BY r.agent;
$$;

-- Each agent's current run if it has one, otherwise its most recent.
CREATE OR REPLACE FUNCTION sp_monitor_latest(p_user_id uuid)
RETURNS TABLE (agent text, status text, action text, tool text, summary text, document_name text, order_no text, started_at timestamptz, finished_at timestamptz)
LANGUAGE sql STABLE AS $$
    SELECT DISTINCT ON (r.agent) r.agent, r.status, r.action, r.tool, r.summary, coalesce(d.document_name, d.original_name), d.order_no, r.started_at, r.finished_at
    FROM agent_runs r LEFT JOIN documents d ON d.id = r.document_id
    WHERE r.started_at > now() - interval '7 days'
      AND (p_user_id IS NULL OR r.document_id IS NULL OR d.owner_user_id = p_user_id)
    ORDER BY r.agent, (r.finished_at IS NULL AND r.started_at > now() - interval '30 minutes') DESC, r.started_at DESC, r.id DESC;
$$;

CREATE OR REPLACE FUNCTION sp_monitor_feed(p_user_id uuid, p_limit int)
RETURNS TABLE (id bigint, agent text, status text, action text, summary text, document_name text, order_no text, started_at timestamptz, finished_at timestamptz)
LANGUAGE sql STABLE AS $$
    SELECT r.id, r.agent, r.status, r.action, r.summary, coalesce(d.document_name, d.original_name), d.order_no, r.started_at, r.finished_at
    FROM agent_runs r LEFT JOIN documents d ON d.id = r.document_id
    WHERE (r.document_id IS NOT NULL OR r.finished_at IS NOT NULL)
      AND (p_user_id IS NULL OR r.document_id IS NULL OR d.owner_user_id = p_user_id)
    ORDER BY r.started_at DESC, r.id DESC LIMIT p_limit;
$$;

-- Documents still moving come first. Each carries the latest run of every agent.
CREATE OR REPLACE FUNCTION sp_monitor_documents(p_user_id uuid, p_limit int)
RETURNS TABLE (id uuid, order_no text, document_name text, doc_type text, source_type text, pipeline_stage text, validation_status text,
               confirmation_status text, upload_status text, last_error text, received_at timestamptz, updated_at timestamptz, runs jsonb)
LANGUAGE sql STABLE AS $$
    SELECT d.id, d.order_no, coalesce(d.document_name, d.original_name), d.doc_type, d.source_type, d.pipeline_stage, d.validation_status,
           d.confirmation_status, d.upload_status, d.last_error, d.received_at, d.updated_at,
           coalesce((SELECT jsonb_agg(to_jsonb(x) ORDER BY x.started_at)
                     FROM (SELECT DISTINCT ON (r.agent) r.agent, r.status, r.action, r.tool, r.summary, r.tool_calls, r.llm_tokens, r.started_at, r.finished_at
                           FROM agent_runs r WHERE r.document_id = d.id ORDER BY r.agent, r.started_at DESC, r.id DESC) x), '[]'::jsonb)
    FROM documents d
    WHERE p_user_id IS NULL OR d.owner_user_id = p_user_id
    ORDER BY (d.pipeline_stage NOT IN ('DONE', 'FAILED') OR d.upload_status IN ('QUEUED', 'UPLOADING')) DESC, d.updated_at DESC
    LIMIT p_limit;
$$;

-- ==================================================================== integration
CREATE OR REPLACE FUNCTION sp_integration_get()
RETURNS SETOF client_integration LANGUAGE sql STABLE AS $$ SELECT * FROM client_integration WHERE id = 1; $$;

CREATE OR REPLACE FUNCTION sp_integration_save(p_upload_format text, p_endpoint_url text, p_auth_type text, p_auth_header text, p_auth_username text,
    p_auth_secret text, p_timeout_seconds int, p_max_retries int, p_receiver_path text, p_receiver_username text, p_receiver_secret text,
    p_db_type text, p_db_host text, p_db_port int, p_db_name text, p_db_username text, p_db_secret text)
RETURNS void LANGUAGE sql AS $$
    UPDATE client_integration SET upload_format = p_upload_format, endpoint_url = p_endpoint_url, auth_type = p_auth_type, auth_header = p_auth_header,
           auth_username = p_auth_username, auth_secret_ciphertext = coalesce(p_auth_secret, auth_secret_ciphertext),
           timeout_seconds = p_timeout_seconds, max_retries = p_max_retries, receiver_path = p_receiver_path, receiver_username = p_receiver_username,
           receiver_secret_ciphertext = coalesce(p_receiver_secret, receiver_secret_ciphertext),
           db_type = p_db_type, db_host = p_db_host, db_port = p_db_port, db_name = p_db_name, db_username = p_db_username,
           db_secret_ciphertext = coalesce(p_db_secret, db_secret_ciphertext), updated_at = now()
    WHERE id = 1;
$$;

-- The API only queues an upload. The worker owns delivery, so MCP stays in one process.
CREATE OR REPLACE FUNCTION sp_upload_queue(p_order_no text, p_document_id uuid, p_user_id uuid, p_triggered_by text)
RETURNS int LANGUAGE plpgsql AS $$
DECLARE v_rows int;
BEGIN
    UPDATE documents SET upload_status = 'QUEUED', upload_triggered_by = p_triggered_by, last_error = NULL, updated_at = now()
    WHERE order_no = p_order_no AND upload_status IN ('READY', 'FAILED')
      AND (p_document_id IS NULL OR id = p_document_id)
      AND (p_user_id IS NULL OR owner_user_id = p_user_id);
    GET DIAGNOSTICS v_rows = ROW_COUNT;
    RETURN v_rows;
END $$;

CREATE OR REPLACE FUNCTION sp_upload_queue_all_ready()
RETURNS int LANGUAGE plpgsql AS $$
DECLARE v_rows int;
BEGIN
    UPDATE documents SET upload_status = 'QUEUED', upload_triggered_by = 'AUTO', updated_at = now()
    WHERE upload_status = 'READY' AND order_no IS NOT NULL;
    GET DIAGNOSTICS v_rows = ROW_COUNT;
    RETURN v_rows;
END $$;

-- Takes one order's queued documents, marking them UPLOADING under a row lock.
CREATE OR REPLACE FUNCTION sp_upload_claim_next()
RETURNS SETOF documents LANGUAGE plpgsql AS $$
DECLARE v_order text;
BEGIN
    SELECT order_no INTO v_order FROM documents WHERE upload_status = 'QUEUED' ORDER BY updated_at FOR UPDATE SKIP LOCKED LIMIT 1;
    IF v_order IS NULL THEN RETURN; END IF;
    RETURN QUERY UPDATE documents SET upload_status = 'UPLOADING', updated_at = now()
                 WHERE order_no = v_order AND upload_status = 'QUEUED' RETURNING *;
END $$;

CREATE OR REPLACE FUNCTION sp_upload_mark(p_document_ids jsonb, p_status text, p_error text)
RETURNS void LANGUAGE sql AS $$
    UPDATE documents SET upload_status = p_status, last_error = p_error, updated_at = now(),
           uploaded_at = CASE WHEN p_status = 'UPLOADED' THEN now() ELSE uploaded_at END
    WHERE id IN (SELECT value::uuid FROM jsonb_array_elements_text(p_document_ids));
$$;

CREATE OR REPLACE FUNCTION sp_upload_log_add(p_order_no text, p_document_ids jsonb, p_upload_format text, p_endpoint_url text, p_status text,
    p_http_status int, p_attempts int, p_response text, p_triggered_by text)
RETURNS void LANGUAGE sql AS $$
    INSERT INTO upload_logs (order_no, document_ids, upload_format, endpoint_url, status, http_status, attempts, response, triggered_by)
    VALUES (p_order_no, p_document_ids, p_upload_format, p_endpoint_url, p_status, p_http_status, p_attempts, p_response, p_triggered_by);
$$;

CREATE OR REPLACE FUNCTION sp_upload_log_list(p_order_no text, p_page int, p_size int)
RETURNS TABLE (id bigint, order_no text, upload_format text, endpoint_url text, status text, http_status int, attempts int, response text,
               triggered_by text, created_at timestamptz, documents int, total bigint)
LANGUAGE sql STABLE AS $$
    SELECT id, order_no, upload_format, endpoint_url, status, http_status, attempts, response, triggered_by, created_at,
           jsonb_array_length(document_ids), count(*) OVER ()
    FROM upload_logs WHERE p_order_no IS NULL OR order_no = p_order_no
    ORDER BY created_at DESC LIMIT p_size OFFSET (p_page - 1) * p_size;
$$;

-- ========================================================================== audit
CREATE OR REPLACE FUNCTION sp_audit_add(p_user_id uuid, p_action text, p_entity text, p_detail jsonb)
RETURNS void LANGUAGE sql AS $$
    INSERT INTO audit_log (user_id, action, entity, detail) VALUES (p_user_id, p_action, p_entity, p_detail);
$$;

CREATE OR REPLACE FUNCTION sp_audit_list(p_page int, p_size int)
RETURNS TABLE (id bigint, user_name text, action text, entity text, detail jsonb, created_at timestamptz, total bigint)
LANGUAGE sql STABLE AS $$
    SELECT a.id, u.full_name, a.action, a.entity, a.detail, a.created_at, count(*) OVER ()
    FROM audit_log a LEFT JOIN users u ON u.id = a.user_id
    ORDER BY a.created_at DESC LIMIT p_size OFFSET (p_page - 1) * p_size;
$$;
-- --------------------------------------------------------------- manual upload
-- Documents a user uploaded by hand, newest first, for the Upload Documents screen.
DROP FUNCTION IF EXISTS sp_manual_upload_list(uuid, text, int, int);
CREATE OR REPLACE FUNCTION sp_manual_upload_list(p_user_id uuid, p_search text, p_page int, p_size int)
RETURNS TABLE (id uuid, order_no text, document_name text, original_name text, doc_type text, page_count int, size_bytes bigint,
               uploaded_by text, pipeline_stage text, ocr_status text, validation_status text, confirmation_status text,
               upload_status text, last_error text, received_at timestamptz, can_delete boolean, total bigint)
LANGUAGE sql STABLE AS $$
    SELECT d.id, d.order_no, coalesce(d.document_name, d.original_name), d.original_name, d.doc_type, d.page_count, d.size_bytes,
           d.sender, d.pipeline_stage, d.ocr_status, d.validation_status, d.confirmation_status, d.upload_status, d.last_error,
           d.received_at, d.pipeline_stage IN ('DONE', 'FAILED') AND d.upload_status NOT IN ('QUEUED', 'UPLOADING', 'UPLOADED'), count(*) OVER ()
    FROM documents d
    WHERE d.source_type = 'MANUAL' AND (p_user_id IS NULL OR d.owner_user_id = p_user_id)
      AND (p_search IS NULL OR d.order_no ILIKE '%' || p_search || '%' OR d.original_name ILIKE '%' || p_search || '%'
           OR d.document_name ILIKE '%' || p_search || '%')
    ORDER BY d.received_at DESC LIMIT p_size OFFSET (p_page - 1) * p_size;
$$;

-- Counters for the cards at the top of the Upload Documents screen.
CREATE OR REPLACE FUNCTION sp_manual_upload_summary(p_user_id uuid)
RETURNS TABLE (uploaded_today bigint, in_progress bigint, awaiting_confirmation bigint, ready_for_upload bigint,
               sent_to_client bigint, needs_attention bigint)
LANGUAGE sql STABLE AS $$
    SELECT count(*) FILTER (WHERE d.received_at >= date_trunc('day', now())),
           count(*) FILTER (WHERE d.pipeline_stage NOT IN ('DONE', 'FAILED')),
           count(*) FILTER (WHERE d.pipeline_stage = 'DONE' AND d.confirmation_status = 'PENDING'),
           count(*) FILTER (WHERE d.upload_status = 'READY'),
           count(*) FILTER (WHERE d.upload_status = 'UPLOADED'),
           count(*) FILTER (WHERE d.pipeline_stage = 'FAILED' OR d.validation_status = 'FAILED' OR d.upload_status = 'FAILED')
    FROM documents d
    WHERE d.source_type = 'MANUAL' AND (p_user_id IS NULL OR d.owner_user_id = p_user_id);
$$;
-- Manual uploads are created by sp_document_create; the Classifier decides their type.
DROP FUNCTION IF EXISTS sp_manual_document_create(text, uuid, uuid, text, text, text, text, text, text, text, bigint, int, text, text);

-- Deletes a manual upload in one step, only while it is safe: the agents have finished
-- and it is not queued, being sent or already sent. Returns what was deleted, or nothing.
CREATE OR REPLACE FUNCTION sp_manual_document_delete(p_id uuid, p_user_id uuid)
RETURNS TABLE (id uuid, order_no text, original_name text, temp_path text)
LANGUAGE sql AS $$
    DELETE FROM documents d
    WHERE d.id = p_id AND d.source_type = 'MANUAL' AND (p_user_id IS NULL OR d.owner_user_id = p_user_id)
      AND d.pipeline_stage IN ('DONE', 'FAILED') AND d.upload_status NOT IN ('QUEUED', 'UPLOADING', 'UPLOADED')
    RETURNING d.id, d.order_no, d.original_name, d.temp_path;
$$;


-- ==================================================================== live monitor: document list with paging and order filter
-- Same rows as sp_monitor_documents, one page at a time, optionally for matching order numbers or names.
CREATE OR REPLACE FUNCTION sp_monitor_document_page(p_user_id uuid, p_search text, p_page int, p_size int)
RETURNS TABLE (id uuid, order_no text, document_name text, doc_type text, source_type text, pipeline_stage text, validation_status text,
               confirmation_status text, upload_status text, last_error text, received_at timestamptz, updated_at timestamptz, runs jsonb, total bigint)
LANGUAGE sql STABLE AS $$
    SELECT d.id, d.order_no, coalesce(d.document_name, d.original_name), d.doc_type, d.source_type, d.pipeline_stage, d.validation_status,
           d.confirmation_status, d.upload_status, d.last_error, d.received_at, d.updated_at,
           coalesce((SELECT jsonb_agg(to_jsonb(x) ORDER BY x.started_at)
                     FROM (SELECT DISTINCT ON (r.agent) r.agent, r.status, r.action, r.tool, r.summary, r.tool_calls, r.llm_tokens, r.started_at, r.finished_at
                           FROM agent_runs r WHERE r.document_id = d.id ORDER BY r.agent, r.started_at DESC, r.id DESC) x), '[]'::jsonb),
           count(*) OVER ()
    FROM documents d
    WHERE (p_user_id IS NULL OR d.owner_user_id = p_user_id)
      AND (p_search IS NULL OR d.order_no ILIKE '%' || p_search || '%' OR coalesce(d.document_name, d.original_name) ILIKE '%' || p_search || '%')
    ORDER BY (d.pipeline_stage NOT IN ('DONE', 'FAILED') OR d.upload_status IN ('QUEUED', 'UPLOADING')) DESC, d.updated_at DESC
    LIMIT p_size OFFSET (p_page - 1) * p_size;
$$;

-- ==================================================================== intake log: Safe Dig mail only
-- Mail with another subject is no longer fetched. Rows logged for it before that change are left
-- in the table (they also mark the mail as seen) but are not shown in the intake log.
CREATE OR REPLACE FUNCTION sp_intake_event_list(p_outcome text, p_page int, p_size int)
RETURNS TABLE (id bigint, source_type text, source_name text, file_name text, sender text, subject text, outcome text,
               reason text, created_at timestamptz, total bigint)
LANGUAGE sql STABLE AS $$
    SELECT id, source_type, source_name, file_name, sender, subject, outcome, reason, created_at, count(*) OVER ()
    FROM intake_events
    WHERE (p_outcome IS NULL OR outcome = p_outcome)
      AND NOT (source_type = 'EMAIL' AND outcome = 'IGNORED' AND reason LIKE 'Subject does not match%')
    ORDER BY created_at DESC LIMIT p_size OFFSET (p_page - 1) * p_size;
$$;
