-- Reference data. ON CONFLICT keeps every statement idempotent and preserves admin edits.

-- Order numbers come only from the PDF, so the old email pattern setting is retired.
UPDATE app_settings SET value = value - 'order_regex' WHERE key = 'intake_rules' AND value ? 'order_regex';

INSERT INTO roles (code, name, description, is_system) VALUES
 ('ADMIN',        'Administrator', 'Full access including configuration', true),
 ('SUPER_USER',   'Super User',    'Sees every order, confirms answers and uploads', true),
 ('SAFEDIG_USER', 'SafeDig User',  'Sees only the orders from their own applications', true)
ON CONFLICT (code) DO NOTHING;

INSERT INTO permissions (code, category, description) VALUES
 ('orders.view_own',   'Orders',  'View own orders and documents'),
 ('orders.view_all',   'Orders',  'View all orders and documents'),
 ('orders.confirm',    'Orders',  'Confirm or correct scanned answers'),
 ('orders.upload',     'Orders',  'Upload documents to the client'),
 ('orders.reprocess',  'Orders',  'Send a document back through the agents'),
 ('admin.users',       'Admin',   'Manage users, roles and permissions'),
 ('admin.intake',      'Admin',   'Manage email and folder intake'),
 ('admin.validation',  'Admin',   'Manage validation, questions and scan settings'),
 ('admin.integration', 'Admin',   'Manage client API and database settings'),
 ('admin.ai',          'Admin',   'Manage Azure OpenAI settings'),
 ('admin.meta',        'Admin',   'Manage asset-owner tables'),
 ('admin.logs',        'Admin',   'View intake, agent, upload and audit logs')
ON CONFLICT (code) DO NOTHING;

INSERT INTO role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM roles r CROSS JOIN permissions p WHERE r.code = 'ADMIN'
ON CONFLICT DO NOTHING;

INSERT INTO role_permissions (role_id, permission_code)
SELECT r.id, p.code FROM roles r
JOIN permissions p ON p.code IN ('orders.view_all', 'orders.view_own', 'orders.confirm', 'orders.upload', 'orders.reprocess')
WHERE r.code = 'SUPER_USER'
ON CONFLICT DO NOTHING;

INSERT INTO role_permissions (role_id, permission_code)
SELECT r.id, 'orders.view_own' FROM roles r WHERE r.code = 'SAFEDIG_USER'
ON CONFLICT DO NOTHING;

INSERT INTO client_integration (id) VALUES (1) ON CONFLICT (id) DO NOTHING;

-- Asset owners supplied by the SafeDig team. Aliases are what plans actually print.
INSERT INTO meta_asset_owner_gas (name, aliases, asset_type) VALUES
 ('Cadent',                   '["Cadent Gas","Cadent Gas Limited"]', 'Gas'),
 ('Wales & West Utilities',   '["Wales and West Utilities","WWU"]', 'Gas'),
 ('SGN',                      '["Scotia Gas Networks","Southern Gas Networks","Scotland Gas Networks"]', 'Gas'),
 ('Northern Gas Networks',    '["NGN"]', 'Gas')
ON CONFLICT (name) DO NOTHING;

INSERT INTO meta_asset_owner_electric (name, aliases, asset_type) VALUES
 ('National Grid Electricity Distribution', '["NGED","Western Power Distribution","WPD"]', 'Electricity'),
 ('National Grid Electricity Transmission', '["NGET","National Grid Electricity"]', 'Electricity'),
 ('Northern Powergrid',                     '["Northern Power Grid","NPG"]', 'Electricity'),
 ('SP Energy Networks',                     '["SPEN","Scottish Power Energy Networks"]', 'Electricity'),
 ('Scottish & Southern Electricity Networks', '["Scottish and Southern Electricity Networks","SSEN","Southern Electric Power Distribution","Scottish Hydro Electric","SSE Power Distribution","Scottish and Southern Energy Power Distribution"]', 'Electricity'),
 ('UK Power Networks',                      '["UKPN","London Power Networks","Eastern Power Networks","South Eastern Power Networks"]', 'Electricity'),
 ('Electricity North West',                 '["ENWL","Electricity North West Limited"]', 'Electricity')
ON CONFLICT (name) DO NOTHING;

INSERT INTO meta_asset_owner_water (name, aliases, asset_type) VALUES
 ('Southern Water',          '["Water for Life"]', 'Water'),
 ('Bristol Water',           '[]', 'Water'),
 ('Thames Water',            '["Thames Water Utilities"]', 'Water'),
 ('South Staffs Water',      '["South Staffordshire Water"]', 'Water'),
 ('Wessex Water',            '[]', 'Water'),
 ('Yorkshire Water',         '[]', 'Water'),
 ('United Utilities',        '["United Utilities Maps"]', 'Water'),
 ('Dwr Cymru Welsh Water',   '["Welsh Water","Dŵr Cymru"]', 'Water'),
 ('South West Water',        '[]', 'Water'),
 ('NWG Property Solutions',  '["Northumbrian Water","Essex & Suffolk Water"]', 'Water'),
 ('SES Water',               '["Sutton and East Surrey Water","seswater"]', 'Water'),
 ('Anglian Water',           '[]', 'Water'),
 ('Severn Trent',            '["Severn Trent Water"]', 'Water')
ON CONFLICT (name) DO NOTHING;

INSERT INTO question_definitions (doc_type, question_key, question, guidance, signals, needs_vision, triggers_htp, sort_order) VALUES
 ('GAS', 'gas_high_pressure_amber',
  'Does the document indicate the presence of high-pressure gas lines (AMBER)?',
  'Look only inside the map for amber or gold pipelines, usually a long dash followed by dots.',
  '["gas_hp_amber"]', false, true, 10),
 ('GAS', 'gas_intermediate_green',
  'Does the document indicate intermediate pressure gas pipelines (Green)?',
  'Look only inside the map for bright green pipelines, usually dash-dot-dot.',
  '["gas_ip_green"]', false, true, 20),
 ('GAS', 'gas_national_hp_purple',
  'Does the document indicate national high pressure gas pipelines (Purple)?',
  'Look only inside the map for purple pipelines. The magenta dashed outline or circle is the dig site boundary and is never a pipeline.',
  '["gas_nhp_purple"]', false, true, 30),
 ('GAS', 'gas_low_pressure_red',
  'Does the document indicate local low pressure gas pipelines (Red)?',
  'Look only inside the map for solid red pipelines. Ignore red text such as the Overview heading.',
  '["gas_lp_red"]', false, true, 40),
 ('GAS', 'gas_warning_box',
  'Warning! or Extreme Caution Text Box?',
  'Look for a red warning box anywhere on the plan sheet, including the panel below the map. The sentence "Warning: PDF designed for A4 colour print" and red emergency phone numbers are not warning boxes.',
  '["gas_red_box","gas_warning_text"]', false, true, 50),
 ('GAS', 'gas_private',
  'Are Works affected by Private Gas?',
  'Yes if the map shows any of: pink shaded areas, "T" symbols, golden triangle symbols, uncapped pipelines (a pipe that stops with no end cap), or a built-up area with no gas pipelines shown.',
  '["gas_private_pink","gas_golden_triangle","gas_private_owner_text","gas_built_up_no_pipes"]', true, true, 60),
 ('ELECTRIC', 'elec_hv_purple',
  'Are your works affected by High Voltage Electric (Purple)?',
  'Look only inside the map. High voltage means above 11kV: purple cables or voltage labels such as 33kV, 66kV or 132kV. 11kV and below is not high voltage. The magenta dashed outline is the dig site boundary.',
  '["elec_hv_purple","elec_hv_label"]', true, true, 10),
 ('ELECTRIC', 'elec_private',
  'Are works affected by Private Electricity Networks?',
  'Yes if the map shows any of: a green hand symbol, green text such as "Embedded Network In This Area", or grey shaded shared areas.',
  '["elec_embedded_text","elec_grey_shared"]', true, true, 20)
ON CONFLICT (question_key) DO NOTHING;
-- Manual upload screen (added later): every role may upload documents by hand.
INSERT INTO permissions (code, category, description) VALUES
 ('orders.manual_upload', 'Orders', 'Upload documents manually from the Upload Documents screen')
ON CONFLICT (code) DO NOTHING;

INSERT INTO role_permissions (role_id, permission_code)
SELECT r.id, 'orders.manual_upload' FROM roles r WHERE r.code IN ('ADMIN', 'SUPER_USER', 'SAFEDIG_USER')
ON CONFLICT DO NOTHING;
