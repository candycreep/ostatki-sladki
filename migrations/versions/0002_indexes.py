"""indexes under the queries of the repositories

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-04

Every index names the query it serves. The partial unique indexes of 0001
already serve two lookups: «the buyer's created booking on an offer»
(find_active) and «is this code taken in the bakery» (code_in_use).
"""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    # Issue by code (FR-05): the booking of a bakery with this code that is
    # created — or already issued, to answer «уже выдана в 19:12» (AC-05.2,
    # AC-05.5). The partial unique index covers only «created» and cannot
    # answer a query over two states.
    op.execute("""
        CREATE INDEX bookings_bakery_code_idx
            ON bookings (bakery_id, pickup_code)
    """)

    # The buyer's created booking on an offer (find_active, AC-03.6).
    # Hypothesis, to be checked by the query plan: a plain index on
    # (buyer_id, offer_id) for the lookup by buyer first.
    op.execute("""
        CREATE INDEX bookings_buyer_offer_idx
            ON bookings (buyer_id, offer_id)
    """)


def downgrade() -> None:
    op.execute("DROP INDEX bookings_buyer_offer_idx")
    op.execute("DROP INDEX bookings_bakery_code_idx")
