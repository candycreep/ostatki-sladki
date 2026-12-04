"""staff members of a bakery

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-04

Entity STAFF_MEMBERS of the lab 2G data model: part of the Bakery aggregate
(docs/domain/aggregates.md) — an account and its role in this bakery. A
many-to-many link with an attribute, so a table of its own. Added by its own
migration, the way an entity joins an existing schema.
"""

from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE staff_members (
            bakery_id   uuid        NOT NULL,
            account_id  uuid        NOT NULL,
            role        text        NOT NULL,
            created_at  timestamptz NOT NULL DEFAULT now(),

            -- Invariant И-15: a staff member is not repeated in a bakery.
            -- The key also serves «staff of a bakery» (bakery_id first).
            CONSTRAINT staff_members_pk PRIMARY KEY (bakery_id, account_id),
            -- Part of the aggregate: goes with the bakery
            CONSTRAINT staff_members_bakery_fk
                FOREIGN KEY (bakery_id) REFERENCES bakeries (id) ON DELETE CASCADE,
            -- An account is disabled, not deleted, while it works somewhere
            CONSTRAINT staff_members_account_fk
                FOREIGN KEY (account_id) REFERENCES accounts (id) ON DELETE RESTRICT,
            CONSTRAINT staff_members_role_allowed CHECK (role IN ('admin', 'seller'))
        )
    """)
    # Invariant И-14 (a bakery has at least one administrator) is not expressed
    # here: a CHECK sees only its own row, and «at least one» is about all rows
    # of the bakery. The aggregate checks it when a bakery is registered (FR-31).
    # No index on account_id yet: no query looks staff up by account before
    # sign-in (lab 4B); the index comes with that query.


def downgrade() -> None:
    op.execute("DROP TABLE staff_members")
