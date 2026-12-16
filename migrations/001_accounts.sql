CREATE TABLE users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email varchar(254) NOT NULL CHECK (email = lower(email)),
    password_hash text NOT NULL,
    full_name varchar(100) NOT NULL CHECK (length(btrim(full_name)) > 0),
    role text NOT NULL DEFAULT 'user' CHECK (role IN ('user','admin')),
    is_active boolean NOT NULL DEFAULT true,
    token_epoch bigint NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX users_email_ci ON users (lower(email));

CREATE TABLE refresh_tokens (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    family_id uuid NOT NULL,
    token_hash char(64) NOT NULL UNIQUE,
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX refresh_by_user ON refresh_tokens(user_id) WHERE revoked_at IS NULL;
CREATE INDEX refresh_by_family ON refresh_tokens(family_id) WHERE revoked_at IS NULL;

CREATE TABLE login_attempts (
    bucket char(64) NOT NULL,
    tried_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX login_window ON login_attempts(bucket, tried_at);
CREATE INDEX login_cleanup ON login_attempts(tried_at);
