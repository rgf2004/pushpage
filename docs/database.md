# Database

pushpage uses **PostgreSQL** for persistence. Schema migrations are managed by Flyway.

## Schema

### pages

| Column | Type | Nullable | Description |
|--------|------|----------|-------------|
| `id` | TEXT (PK) | no | Randomly generated 8-char hex identifier |
| `title` | TEXT | no | Human-readable page title |
| `created_at` | TIMESTAMP | no | Timestamp of when the page was published |
| `deleted_at` | TIMESTAMP | yes | Timestamp of soft-deletion; `NULL` for live pages |
| `expires_at` | TIMESTAMP | yes | Scheduled deletion time. `NULL` only occurs on rows written before this column existed (pre-`V4`) and is swept up by the cleanup job's created-at fallback based on `created_at` — every row written by the app always has a concrete `expires_at`. |
| `user_id` | TEXT (FK → users.id) | yes | Owner of the page |
| `pinned` | BOOLEAN | no | `true` for a permanent page the owner chose to keep. Its `expires_at` is `NULL` and the cleanup job skips it. Default `false`. A `NULL` `expires_at` alone does not mean permanent (pre-`V4` rows have it too). |

**Indexes:**

| Name | Column | Purpose |
|------|--------|---------|
| `idx_pages_created_at` | `created_at` | Speeds up chronological ordering and range queries |
| `idx_pages_expires_at` | `expires_at` | Speeds up the cleanup predicate scan |
| `idx_pages_user_id` | `user_id` | Speeds up per-user page lookups (e.g. `GET /admin/users` active page count) |
| `idx_pages_user_pinned` | `user_id` (partial: `pinned AND deleted_at IS NULL`) | Counts a user's permanent pages for the cap |

---

### users

| Column | Type | Nullable | Description |
|--------|------|----------|-------------|
| `id` | TEXT (PK) | no | Randomly generated 8-char hex identifier |
| `email` | TEXT | yes | Contact email; login identifier |
| `api_key_hash` | TEXT | no | SHA-256 hex digest of the raw API key |
| `password_hash` | TEXT | yes | BCrypt hash of the account password |
| `created_at` | TIMESTAMP | no | Timestamp of account creation |
| `active` | BOOLEAN | no | `true` = active, `false` = deactivated (default: `true`) |
| `admin` | BOOLEAN | no | `true` = admin, `false` = regular user (default: `false`) |
| `password_changed_at` | TIMESTAMP | yes | Set when the password is reset. JWTs carry this value (`pwd_v` claim) and stop working once it changes. `NULL` until the first change. |

**Indexes:**

| Name | Column | Purpose |
|------|--------|---------|
| `idx_users_api_key_hash` | `api_key_hash` | Fast lookup on every authenticated request |
| `idx_users_email_unique` | `email` | Unique partial index enforcing email uniqueness where `email IS NOT NULL` |

### password_reset_tokens

| Column | Type | Nullable | Description |
|--------|------|----------|-------------|
| `token_hash` | TEXT (PK) | no | SHA-256 hex digest of the reset token (the raw token is never stored) |
| `user_id` | TEXT (FK → users.id, `ON DELETE CASCADE`) | no | The user the token resets |
| `expires_at` | TIMESTAMP | no | Token is invalid at or after this time |
| `created_at` | TIMESTAMP | no | When the token was issued |
| `email_delivered` | BOOLEAN | no | `true` if the link was emailed to the user, which proves mailbox ownership on redemption |

A user has at most one row (issuing a token replaces the old one). Rows are deleted on redemption, and expired rows are purged by a scheduled job.

| Index | Column | Purpose |
|-------|--------|---------|
| `idx_password_reset_tokens_user_id` | `user_id` | Replace/delete a user's token |

## Migrations

All schema changes must go through a versioned Flyway migration in `src/main/resources/db/migration/`. Never modify the schema directly.

Migration files follow the naming convention: `V{version}__{description}.sql`

| File | Description |
|------|-------------|
| `V1__create_pages_table.sql` | Initial `pages` table (`id`, `title`, `created_at`) |
| `V2__add_deleted_at_and_index.sql` | Adds `deleted_at` to `pages`; adds `idx_pages_created_at` |
| `V3__add_users_table.sql` | Creates `users` table; adds `user_id` FK column to `pages` |
| `V4__add_expires_at_to_pages.sql` | Adds `expires_at` to `pages`; adds `idx_pages_expires_at` |
| `V5__convert_active_admin_to_boolean.sql` | Converts `active` and `admin` columns in `users` from `INTEGER` to `BOOLEAN` |
| `V6__add_password_hash.sql` | Adds `password_hash` to `users`; drops `username`; adds `idx_users_email_unique` |
| `V7__add_user_id_index_to_pages.sql` | Adds `idx_pages_user_id` on `pages(user_id)` |
| `V1005__add_pinned_to_pages.sql` | Adds `pages.pinned` (permanent pages) and `idx_pages_user_pinned` |
