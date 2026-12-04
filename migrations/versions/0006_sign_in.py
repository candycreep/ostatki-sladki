"""sign-in: password hashes and refresh tokens

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-04

ADR-0004: own accounts with e-mail and password, a 15-minute access token that is
checked without the database, and a refresh token kept here — as a hash.
"""

from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    # Argon2id hash only; the plain password is never stored. NULL — the account
    # cannot sign in (created by the operator before its password is set)
    op.execute("ALTER TABLE accounts ADD COLUMN password_hash text")
    # The same defence in depth as in lab 4A: whatever path writes the column, a plain
    # password or a fast hash (sha256, md5) is refused by the database
    op.execute("""
        ALTER TABLE accounts ADD CONSTRAINT accounts_password_is_argon2id
            CHECK (password_hash IS NULL OR password_hash LIKE '$argon2id$%')
    """)

    op.execute("""
        CREATE TABLE refresh_tokens (
            id          uuid        PRIMARY KEY,
            account_id  uuid        NOT NULL,
            token_hash  text        NOT NULL,
            expires_at  timestamptz NOT NULL,
            revoked_at  timestamptz,
            created_at  timestamptz NOT NULL DEFAULT now(),
            -- Tokens go with their account
            CONSTRAINT refresh_tokens_account_fk
                FOREIGN KEY (account_id) REFERENCES accounts (id) ON DELETE CASCADE,
            -- The exchange finds a token by its hash
            CONSTRAINT refresh_tokens_hash_unique UNIQUE (token_hash),
            CONSTRAINT refresh_tokens_expiry_after_issue CHECK (expires_at > created_at)
        )
    """)
    # «Revoke every token of an account» when the account is disabled (NFR-02)
    op.execute("CREATE INDEX refresh_tokens_account_idx ON refresh_tokens (account_id)")
    # «The bakery and role of a staff account» at sign-in: the key of 0003 starts
    # with bakery_id and cannot serve a lookup by account
    op.execute("CREATE INDEX staff_members_account_idx ON staff_members (account_id)")


def downgrade() -> None:
    # Hashes are lost on rollback: accounts can no longer sign in until passwords are set
    op.execute("DROP INDEX staff_members_account_idx")
    op.execute("DROP TABLE refresh_tokens")
    op.execute("ALTER TABLE accounts DROP COLUMN password_hash")  # its CHECK goes with it
