"""idempotency keys of POST requests

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-04

AC-01.2 and AC-03.7: a repeated form with the same Idempotency-Key gives the first
result. The model of lab 2G kept the keys as columns of offers and bookings
(publish_key, booking_key); here they are a table of their own — a key is a fact
of the HTTP exchange, not of the offer or the booking (docs/architecture/data-notes.md).
"""

from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE idempotency_keys (
            account_id   uuid        NOT NULL,
            operation    text        NOT NULL,
            key          uuid        NOT NULL,
            fingerprint  text        NOT NULL,
            resource_id  uuid,
            created_at   timestamptz NOT NULL,
            -- The key is the client's: two accounts with one key never meet, and one
            -- account may use one key for two different operations
            CONSTRAINT idempotency_keys_pk PRIMARY KEY (account_id, operation, key),
            CONSTRAINT idempotency_keys_account_fk
                FOREIGN KEY (account_id) REFERENCES accounts (id) ON DELETE CASCADE,
            CONSTRAINT idempotency_keys_operation_allowed
                CHECK (operation IN ('publish_offer', 'create_booking'))
        )
    """)
    # «Keys older than a day» for the clean-up command: the read itself skips them
    op.execute("CREATE INDEX idempotency_keys_created_idx ON idempotency_keys (created_at)")


def downgrade() -> None:
    op.execute("DROP TABLE idempotency_keys")
