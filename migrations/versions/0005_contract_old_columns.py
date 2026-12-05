"""contract: drop the author and reason columns of a booking

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-04

Step 3 of expand-then-contract (release 0.8.2). Since release 0.8.1 the author and
the reason of an issue or a cancellation are read from booking_status_changes; no
running version reads these columns any more. The moments issued_at and cancelled_at
stay in the booking: the CHECKs of invariant И-11 tie them to the state of the row.
"""

from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    # The rule «the bakery names a reason» now lives in booking_status_changes
    op.execute("ALTER TABLE bookings DROP CONSTRAINT bookings_bakery_cancellation_has_reason")
    op.execute("ALTER TABLE bookings DROP COLUMN cancel_reason")
    op.execute("ALTER TABLE bookings DROP COLUMN cancelled_by")  # its foreign key goes with it
    op.execute("ALTER TABLE bookings DROP COLUMN issued_by")


def downgrade() -> None:
    """Partial rollback: the schema returns, the data only where the changes have it.

    Values are restored from booking_status_changes. A change whose author account
    was deleted later comes back without an author, as it would have in the column
    (ON DELETE SET NULL). Nothing written after this migration is lost, because
    every change is still written to booking_status_changes.
    """
    op.execute("""
        ALTER TABLE bookings
            ADD COLUMN issued_by     uuid,
            ADD COLUMN cancelled_by  uuid,
            ADD COLUMN cancel_reason text
    """)
    op.execute("""
        UPDATE bookings b
           SET issued_by     = CASE WHEN c.to_status = 'issued' THEN c.changed_by END,
               cancelled_by  = CASE WHEN c.to_status <> 'issued' THEN c.changed_by END,
               cancel_reason = c.reason
          FROM booking_status_changes c
         WHERE c.booking_id = b.id
    """)
    op.execute("""
        ALTER TABLE bookings
            ADD CONSTRAINT bookings_issued_by_fk
                FOREIGN KEY (issued_by) REFERENCES accounts (id) ON DELETE SET NULL,
            ADD CONSTRAINT bookings_cancelled_by_fk
                FOREIGN KEY (cancelled_by) REFERENCES accounts (id) ON DELETE SET NULL,
            ADD CONSTRAINT bookings_bakery_cancellation_has_reason
                CHECK (status <> 'cancelled_by_bakery' OR cancel_reason IS NOT NULL)
    """)
