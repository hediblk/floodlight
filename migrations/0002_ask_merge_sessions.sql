-- Merge 1:1 ask_agent_sessions into ask_conversations so each Ask turn uses one conversation row
-- and two fewer SQL statements. Keep separate JSON columns so D1 queries can inspect them cleanly.
-- Apply once on live D1:
--   npx wrangler d1 execute floodlight --remote --file=migrations/0002_ask_merge_sessions.sql

ALTER TABLE ask_conversations ADD COLUMN items TEXT NOT NULL DEFAULT '[]';
ALTER TABLE ask_conversations ADD COLUMN registry TEXT NOT NULL DEFAULT '{}';

UPDATE ask_conversations
SET items = COALESCE((SELECT items FROM ask_agent_sessions WHERE conversation_id = ask_conversations.id), '[]'),
    registry = COALESCE((SELECT registry FROM ask_agent_sessions WHERE conversation_id = ask_conversations.id), '{}');

DROP TABLE IF EXISTS ask_agent_sessions;
