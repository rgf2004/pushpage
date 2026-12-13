-- Permanent ("pinned") pages: kept until the owner unpins or deletes them. expires_at is NULL while pinned,
-- but NULL alone cannot mean permanent (pre-V4 pages also have NULL and are cleaned up by age).
ALTER TABLE pages ADD COLUMN pinned BOOLEAN NOT NULL DEFAULT false;

CREATE INDEX idx_pages_user_pinned ON pages (user_id) WHERE pinned AND deleted_at IS NULL;
