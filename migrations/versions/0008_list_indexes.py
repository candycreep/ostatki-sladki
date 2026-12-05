"""indexes under the list queries of the API

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-04

Each index names its query in adapters/postgres/catalog.py. Plans are recorded
in docs/architecture/data-notes.md.
"""

from alembic import op

revision = "0008"
down_revision = "0007"


def upgrade() -> None:
    # «My bookings, newest first», a page after a position (GET /v1/bookings, FR-03).
    # id breaks ties of equal moments, so a page never repeats or skips a booking
    op.execute("""
        CREATE INDEX bookings_buyer_recent_idx
            ON bookings (buyer_id, created_at DESC, id DESC)
    """)
    # «Offers of a bakery on a day» — the cabinet and the day list (FR-01, FR-04)
    op.execute("""
        CREATE INDEX offers_bakery_window_idx
            ON offers (bakery_id, window_starts_at)
    """)
    # «Bookings of these offers» — the day list joins bookings by offer
    op.execute("CREATE INDEX bookings_offer_idx ON bookings (offer_id)")


def downgrade() -> None:
    op.execute("DROP INDEX bookings_offer_idx")
    op.execute("DROP INDEX offers_bakery_window_idx")
    op.execute("DROP INDEX bookings_buyer_recent_idx")
