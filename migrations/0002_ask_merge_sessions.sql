-- Stage 1 (additive, run once): add items and registry columns to ask_conversations and
-- backfill from ask_agent_sessions while leaving ask_agent_sessions intact for the running service.
-- Apply BEFORE deploying the updated Ask service:
--   npx wrangler d1 execute floodlight --remote --file=migrations/0002_ask_merge_sessions.sql
-- If interrupted after the first ALTER TABLE, run only the remaining statements.
-- After Render deploys and is verified, run migrations/0003_ask_drop_legacy_sessions.sql.

ALTER TABLE ask_conversations ADD COLUMN items TEXT NOT NULL DEFAULT '[]';
ALTER TABLE ask_conversations ADD COLUMN registry TEXT NOT NULL DEFAULT '{}';

UPDATE ask_conversations
SET items = COALESCE((SELECT items FROM ask_agent_sessions WHERE conversation_id = ask_conversations.id), '[]'),
    registry = COALESCE((SELECT registry FROM ask_agent_sessions WHERE conversation_id = ask_conversations.id), '{}');
