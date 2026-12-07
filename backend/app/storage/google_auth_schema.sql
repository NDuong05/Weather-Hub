ALTER TABLE weatherhub.users ADD COLUMN IF NOT EXISTS display_name TEXT;
ALTER TABLE weatherhub.users ADD COLUMN IF NOT EXISTS avatar_url TEXT;

CREATE TABLE IF NOT EXISTS weatherhub.google_identities (
    subject TEXT PRIMARY KEY,
    user_id BIGINT NOT NULL UNIQUE REFERENCES weatherhub.users(id) ON DELETE CASCADE,
    email TEXT,
    linked_at BIGINT
);
ALTER TABLE weatherhub.google_identities ADD COLUMN IF NOT EXISTS email TEXT;
ALTER TABLE weatherhub.google_identities ADD COLUMN IF NOT EXISTS linked_at BIGINT;

CREATE TABLE IF NOT EXISTS weatherhub.google_login_tickets (
    ticket_hash TEXT PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES weatherhub.users(id) ON DELETE CASCADE,
    expires_at BIGINT NOT NULL,
    browser_challenge TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS weatherhub.google_link_intents (
    intent_hash TEXT PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES weatherhub.users(id) ON DELETE CASCADE,
    mode TEXT NOT NULL CHECK (mode IN ('link', 'change')),
    state_hash TEXT,
    expires_at BIGINT NOT NULL
);

GRANT SELECT, INSERT, UPDATE, DELETE ON
    weatherhub.google_identities,
    weatherhub.google_login_tickets,
    weatherhub.google_link_intents
TO weatherhub_runtime;
