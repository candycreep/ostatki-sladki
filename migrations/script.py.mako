"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}
"""

from alembic import op

revision = ${repr(up_revision)}
down_revision = ${repr(down_revision)}


def upgrade() -> None:
    # Plain SQL, written by hand (ADR-0006). Name every constraint: the code
    # recognises a broken rule by the constraint name.
    op.execute("""
    """)


def downgrade() -> None:
    # Undo upgrade() in reverse order. If the rollback loses data, say so here.
    op.execute("""
    """)
