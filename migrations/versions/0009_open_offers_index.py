"""Index the end of published pickup windows for nearby search (NFR-01)."""

from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.execute(
        "CREATE INDEX offers_open_window_idx ON offers (window_ends_at) WHERE status = 'active'"
    )


def downgrade() -> None:
    op.execute("DROP INDEX offers_open_window_idx")
