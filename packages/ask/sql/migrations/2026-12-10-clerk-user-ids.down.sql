-- Restores the Supabase owners. Chats started after the switch have none and are deleted.
BEGIN;
SET LOCAL ROLE ask_service;
DELETE FROM ask.conversations WHERE supabase_user_id IS NULL;
ALTER TABLE ask.conversations ALTER COLUMN user_id TYPE uuid USING supabase_user_id;
ALTER TABLE ask.conversations DROP COLUMN supabase_user_id;
COMMIT;
