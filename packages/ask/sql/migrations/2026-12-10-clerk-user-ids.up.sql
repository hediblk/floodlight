-- Clerk user IDs are strings such as user_2abc, not UUIDs.
-- Keeps each Supabase owner so the down migration can restore them.
BEGIN;
SET LOCAL ROLE ask_service;
ALTER TABLE ask.conversations ADD COLUMN supabase_user_id uuid;
UPDATE ask.conversations SET supabase_user_id = user_id;
ALTER TABLE ask.conversations ALTER COLUMN user_id TYPE text USING user_id::text;
COMMIT;

-- To keep an account's earlier chats, move them to its Clerk ID outside version control:
-- UPDATE ask.conversations SET user_id = '<clerk user ID>' WHERE supabase_user_id = '<supabase user ID>';
