ALTER TABLE weatherhub.system_notifications
    ADD COLUMN IF NOT EXISTS recipient_user_id BIGINT REFERENCES weatherhub.users(id) ON DELETE CASCADE;
ALTER TABLE weatherhub.system_notifications
    ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'manual';
ALTER TABLE weatherhub.system_notifications
    ADD COLUMN IF NOT EXISTS event_type TEXT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'system_notifications_source_check'
          AND conrelid = 'weatherhub.system_notifications'::regclass
    ) THEN
        ALTER TABLE weatherhub.system_notifications
            ADD CONSTRAINT system_notifications_source_check
            CHECK (source IN ('manual', 'system'));
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS ix_system_notifications_recipient_order
    ON weatherhub.system_notifications(recipient_user_id, is_active, pinned DESC, created_at DESC, id DESC);
