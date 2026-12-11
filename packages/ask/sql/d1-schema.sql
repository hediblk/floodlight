-- Ask's chats in the shared D1 database `floodlight`, beside the refresh's football_ tables.
CREATE TABLE IF NOT EXISTS ask_conversations (
    id text PRIMARY KEY,
    user_id text NOT NULL,
    created_at text NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    revision text
);

CREATE TABLE IF NOT EXISTS ask_turns (
    conversation_id text NOT NULL,
    n integer NOT NULL CHECK (n > 0),
    question text NOT NULL,
    subject text,
    answer text NOT NULL,
    revision text NOT NULL,
    created_at text NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    PRIMARY KEY (conversation_id, n)
);

CREATE TABLE IF NOT EXISTS ask_agent_sessions (
    conversation_id text PRIMARY KEY,
    items text NOT NULL,
    registry text NOT NULL
);

CREATE INDEX IF NOT EXISTS ask_conversations_user_id_idx ON ask_conversations (user_id);
CREATE INDEX IF NOT EXISTS ask_turns_conversation_created_at_idx ON ask_turns (conversation_id, created_at);
