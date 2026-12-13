-- IdeaHub database schema (PDF page 4: users, ideas, votes, comments).
-- "IF NOT EXISTS" means it is safe to run this file every time the app starts.
-- If you ever change a table's columns, delete instance/ideahub.sqlite (dev only!)
-- and restart, so the tables are created again from this file.

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    -- COLLATE NOCASE: "Ahmed" and "ahmed" count as the same value, so UNIQUE
    -- also blocks case-only duplicates (BR01).
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,              -- never the real password
    full_name     TEXT,
    bio           TEXT,
    avatar_url    TEXT,
    role          TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('member', 'admin')),
    created_at    TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ideas (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id          INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title            TEXT NOT NULL,
    description      TEXT NOT NULL,
    category         TEXT,
    status           TEXT NOT NULL DEFAULT 'pending'          -- BR03
                     CHECK (status IN ('pending', 'approved', 'rejected', 'archived')),
    is_featured      INTEGER NOT NULL DEFAULT 0 CHECK (is_featured IN (0, 1)),
    rejection_reason TEXT,
    created_at       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    published_at     TEXT,
    updated_at       TEXT,
    -- Safety nets so the database itself refuses data that breaks the rules:
    -- BR12: a rejected idea must have a (non-blank) reason.
    CHECK (status <> 'rejected' OR length(trim(COALESCE(rejection_reason, ''))) > 0),
    -- BR10: only approved ideas can be featured.
    CHECK (is_featured = 0 OR status = 'approved')
);

CREATE TABLE IF NOT EXISTS votes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    idea_id    INTEGER NOT NULL REFERENCES ideas(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, idea_id)                                  -- BR06: one vote per idea
);

CREATE TABLE IF NOT EXISTS comments (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    idea_id    INTEGER NOT NULL REFERENCES ideas(id) ON DELETE CASCADE,
    content    TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT
);
