CREATE TABLE IF NOT EXISTS weatherhub.google_identities (
    subject TEXT PRIMARY KEY,
    user_id BIGINT NOT NULL UNIQUE REFERENCES weatherhub.users(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS weatherhub.google_login_tickets (
    ticket_hash TEXT PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES weatherhub.users(id) ON DELETE CASCADE,
    expires_at BIGINT NOT NULL,
    browser_challenge TEXT NOT NULL
);
GRANT SELECT, INSERT, DELETE ON weatherhub.google_identities, weatherhub.google_login_tickets TO weatherhub_runtime;
