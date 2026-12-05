"""expand: booking status changes in a table of their own

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-04

Step 1 of expand-then-contract (release 0.8.0). A booking ends one way: issued
(FR-05), cancelled by the buyer (FR-06) or by the bakery (FR-14). The schema of
0001 keeps every way in columns of its own — issued_by, cancelled_by,
cancel_reason — and every new way (a staff member marking a no-show, an
operator correcting a mistake) would add another pair. One table of changes
holds them all: who, when, from what, to what, why.

This migration only adds and copies; nothing is removed. Code of this release
writes to both places and reads the old columns. Release 0.8.1 reads the table;
release 0.8.2 (migration 0005) removes the old columns.
"""

from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE booking_status_changes (
            id           uuid        PRIMARY KEY,
            booking_id   uuid        NOT NULL,
            from_status  text        NOT NULL,
            to_status    text        NOT NULL,
            changed_by   uuid,
            reason       text,
            changed_at   timestamptz NOT NULL,

            -- Part of the Booking aggregate: goes with the booking
            CONSTRAINT booking_status_changes_booking_fk
                FOREIGN KEY (booking_id) REFERENCES bookings (id) ON DELETE CASCADE,
            -- The fact outlives the account that made it
            CONSTRAINT booking_status_changes_changed_by_fk
                FOREIGN KEY (changed_by) REFERENCES accounts (id) ON DELETE SET NULL,
            -- Invariant И-7: every change starts from «created» and ends the booking,
            -- so a booking changes once. The key also serves «the change of a booking»
            CONSTRAINT booking_status_changes_from_created CHECK (from_status = 'created'),
            CONSTRAINT booking_status_changes_to_allowed
                CHECK (to_status IN ('issued', 'cancelled_by_buyer', 'cancelled_by_bakery')),
            CONSTRAINT booking_status_changes_one_per_booking UNIQUE (booking_id),
            -- FR-14 moves here with the reason: it survives migration 0005
            CONSTRAINT booking_status_changes_bakery_cancellation_has_reason
                CHECK (to_status <> 'cancelled_by_bakery' OR reason IS NOT NULL)
        )
    """)

    # The changes made before this release: no issue, no cancellation, no reason lost
    op.execute("""
        INSERT INTO booking_status_changes
               (id, booking_id, from_status, to_status, changed_by, reason, changed_at)
        SELECT gen_random_uuid(), id, 'created', status,
               CASE WHEN status = 'issued' THEN issued_by ELSE cancelled_by END,
               cancel_reason,
               CASE WHEN status = 'issued' THEN issued_at ELSE cancelled_at END
          FROM bookings
         WHERE status <> 'created'
    """)


def downgrade() -> None:
    # Complete: the old columns still hold everything this table does
    op.execute("DROP TABLE booking_status_changes")
