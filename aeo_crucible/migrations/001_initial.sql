BEGIN;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS providers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    type TEXT NOT NULL,
    config_json TEXT NOT NULL,
    secret_ref TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS role_presets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    provider_id INTEGER NOT NULL,
    prompt_family TEXT,
    config_json TEXT NOT NULL,
    timeout_seconds INTEGER,
    supports_resume INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (provider_id) REFERENCES providers(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS profile_slots (
    profile_id INTEGER NOT NULL,
    slot_name TEXT NOT NULL,
    role_preset_id INTEGER NOT NULL,
    PRIMARY KEY (profile_id, slot_name),
    FOREIGN KEY (profile_id) REFERENCES profiles(id) ON DELETE CASCADE,
    FOREIGN KEY (role_preset_id) REFERENCES role_presets(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS recipes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    activity TEXT NOT NULL,
    profile_id INTEGER NOT NULL,
    loops INTEGER NOT NULL,
    output_template TEXT NOT NULL,
    default_cwd TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (profile_id) REFERENCES profiles(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS prompts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    activity TEXT NOT NULL,
    slot_name TEXT NOT NULL,
    stage TEXT NOT NULL,
    prompt_family TEXT,
    role_preset_id INTEGER,
    template TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (role_preset_id) REFERENCES role_presets(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recipe_id INTEGER,
    activity TEXT NOT NULL,
    input_text TEXT,
    output_path TEXT,
    artifact_dir TEXT,
    cwd TEXT,
    status TEXT NOT NULL,
    loops_configured INTEGER NOT NULL,
    loops_completed INTEGER NOT NULL DEFAULT 0,
    started_at TEXT,
    finished_at TEXT,
    FOREIGN KEY (recipe_id) REFERENCES recipes(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS interactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    loop_number INTEGER NOT NULL,
    slot_name TEXT NOT NULL,
    role_preset_id INTEGER NOT NULL,
    provider_id INTEGER NOT NULL,
    prompt TEXT NOT NULL,
    response TEXT,
    session_id TEXT,
    duration_ms INTEGER,
    success INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES runs(id) ON DELETE CASCADE,
    FOREIGN KEY (role_preset_id) REFERENCES role_presets(id) ON DELETE RESTRICT,
    FOREIGN KEY (provider_id) REFERENCES providers(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type TEXT NOT NULL,
    entity_name TEXT NOT NULL,
    before_json TEXT,
    after_json TEXT,
    actor TEXT,
    host TEXT,
    cwd TEXT,
    command TEXT,
    source TEXT,
    created_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_prompt_role_override
    ON prompts(activity, slot_name, stage, role_preset_id)
    WHERE role_preset_id IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS ux_prompt_family
    ON prompts(activity, slot_name, stage, prompt_family)
    WHERE role_preset_id IS NULL AND prompt_family IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS ux_prompt_global
    ON prompts(activity, slot_name, stage)
    WHERE role_preset_id IS NULL AND prompt_family IS NULL;

COMMIT;
