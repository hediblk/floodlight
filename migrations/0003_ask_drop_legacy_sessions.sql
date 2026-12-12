-- Stage 2 (post-deploy cleanup): run ONLY after the updated Ask service is live and verified on Render
-- (wait ~2 minutes after cutover so in-flight turns finish, and take a D1 Time Travel bookmark first).
-- Rollback to the old Ask service is only safe before running this file.
--   npx wrangler d1 execute floodlight --remote --file=migrations/0003_ask_drop_legacy_sessions.sql

-- Resync any session rows written by the old service during the deploy window without overwriting
-- conversations already updated by the new service.
UPDATE ask_conversations
SET items = (SELECT s.items FROM ask_agent_sessions s WHERE s.conversation_id = ask_conversations.id),
    registry = (SELECT s.registry FROM ask_agent_sessions s WHERE s.conversation_id = ask_conversations.id)
WHERE EXISTS (
    SELECT 1 FROM ask_agent_sessions s
    WHERE s.conversation_id = ask_conversations.id
      AND json_array_length(s.items) > json_array_length(ask_conversations.items)
);

DROP TABLE IF EXISTS ask_agent_sessions;
