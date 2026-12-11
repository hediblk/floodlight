BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'ask_service') THEN
        CREATE ROLE ask_service LOGIN;
    END IF;
END
$$;
GRANT ask_service TO CURRENT_USER;
CREATE SCHEMA IF NOT EXISTS ask AUTHORIZATION ask_service;

SET LOCAL ROLE ask_service;
CREATE TABLE IF NOT EXISTS ask.conversations (
    id uuid PRIMARY KEY,
    user_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    revision text
);

CREATE TABLE IF NOT EXISTS ask.turns (
    conversation_id uuid NOT NULL REFERENCES ask.conversations (id) ON DELETE CASCADE,
    n integer NOT NULL CHECK (n > 0),
    question text NOT NULL,
    subject jsonb,
    answer jsonb NOT NULL,
    revision text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (conversation_id, n)
);

CREATE TABLE IF NOT EXISTS ask.agent_sessions (
    conversation_id uuid PRIMARY KEY REFERENCES ask.conversations (id) ON DELETE CASCADE,
    items jsonb NOT NULL,
    registry jsonb NOT NULL
);

CREATE INDEX IF NOT EXISTS conversations_user_id_idx ON ask.conversations (user_id);
CREATE INDEX IF NOT EXISTS turns_conversation_created_at_idx ON ask.turns (conversation_id, created_at);

ALTER TABLE ask.conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE ask.turns ENABLE ROW LEVEL SECURITY;
ALTER TABLE ask.agent_sessions ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON SCHEMA ask FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON ALL TABLES IN SCHEMA ask FROM PUBLIC, anon, authenticated, service_role;

COMMIT;
