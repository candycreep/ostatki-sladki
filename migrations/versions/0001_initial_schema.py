"""initial schema: accounts, bakeries, pickup points, offers, bookings

Revision ID: 0001
Revises:
Create Date: 2026-12-04

The data model of lab 2G (docs/architecture/data/model.mmd), written as SQL.
Differences from the model are listed in docs/architecture/data-notes.md.
"""

from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    # Accounts of buyers and staff (context «Доступ»). Passwords arrive in lab 4B
    # together with sign-in, as Argon2id hashes only (ADR-0004).
    op.execute("""
        CREATE TABLE accounts (
            id           uuid        PRIMARY KEY,
            email        text        NOT NULL,
            kind         text        NOT NULL,
            created_at   timestamptz NOT NULL DEFAULT now(),
            disabled_at  timestamptz,
            CONSTRAINT accounts_email_unique  UNIQUE (email),
            -- The natural key is stored in lower case: two spellings, one account
            CONSTRAINT accounts_email_lower   CHECK (email = lower(email)),
            CONSTRAINT accounts_email_shape   CHECK (email ~ '^[^@[:space:]]+@[^@[:space:]]+$'),
            CONSTRAINT accounts_kind_allowed  CHECK (kind IN ('buyer', 'staff'))
        )
    """)

    op.execute("""
        CREATE TABLE bakeries (
            id          uuid        PRIMARY KEY,
            name        text        NOT NULL,
            created_at  timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT bakeries_name_not_blank CHECK (length(trim(name)) > 0)
        )
    """)

    # Part of the Bakery aggregate: removed together with the bakery.
    op.execute("""
        CREATE TABLE pickup_points (
            id          uuid          PRIMARY KEY,
            bakery_id   uuid          NOT NULL,
            address     text          NOT NULL,
            latitude    numeric(9, 6) NOT NULL,
            longitude   numeric(9, 6) NOT NULL,
            time_zone   text          NOT NULL,
            created_at  timestamptz   NOT NULL DEFAULT now(),
            CONSTRAINT pickup_points_bakery_fk
                FOREIGN KEY (bakery_id) REFERENCES bakeries (id) ON DELETE CASCADE,
            -- Invariant И-12: exactly one pickup point per bakery (C-11)
            CONSTRAINT pickup_points_one_per_bakery  UNIQUE (bakery_id),
            -- Target of the offers' key: the point of an offer is a point of its bakery
            CONSTRAINT pickup_points_id_bakery_unique UNIQUE (id, bakery_id),
            CONSTRAINT pickup_points_address_not_blank CHECK (length(trim(address)) > 0),
            -- Invariant И-13: a point has coordinates (NOT NULL) and they are real ones
            CONSTRAINT pickup_points_latitude_range  CHECK (latitude BETWEEN -90 AND 90),
            CONSTRAINT pickup_points_longitude_range CHECK (longitude BETWEEN -180 AND 180),
            CONSTRAINT pickup_points_time_zone_not_blank CHECK (length(trim(time_zone)) > 0)
        )
    """)

    op.execute("""
        CREATE TABLE offers (
            id                     uuid        PRIMARY KEY,
            bakery_id              uuid        NOT NULL,
            pickup_point_id        uuid        NOT NULL,
            title                  text        NOT NULL,
            contents               text        NOT NULL,
            regular_price_kopecks  integer     NOT NULL,
            reduced_price_kopecks  integer     NOT NULL,
            bundle_count           integer     NOT NULL,
            remaining              integer     NOT NULL,
            window_starts_at       timestamptz NOT NULL,
            window_ends_at         timestamptz NOT NULL,
            status                 text        NOT NULL DEFAULT 'active',
            created_at             timestamptz NOT NULL DEFAULT now(),
            withdrawn_at           timestamptz,

            -- An offer is kept after its bakery stops working: RESTRICT, not CASCADE
            CONSTRAINT offers_bakery_fk
                FOREIGN KEY (bakery_id) REFERENCES bakeries (id) ON DELETE RESTRICT,
            CONSTRAINT offers_pickup_point_fk
                FOREIGN KEY (pickup_point_id, bakery_id)
                REFERENCES pickup_points (id, bakery_id) ON DELETE RESTRICT,
            -- Target of the bookings' key: a booking belongs to the bakery of its offer
            CONSTRAINT offers_id_bakery_unique UNIQUE (id, bakery_id),

            CONSTRAINT offers_title_not_blank    CHECK (length(trim(title)) > 0),
            CONSTRAINT offers_contents_not_blank CHECK (length(trim(contents)) > 0),
            -- Invariant И-2
            CONSTRAINT offers_price_valid
                CHECK (reduced_price_kopecks > 0 AND reduced_price_kopecks < regular_price_kopecks),
            CONSTRAINT offers_bundle_count_range CHECK (bundle_count BETWEEN 1 AND 50),
            -- Invariant И-1, and the last line of NFR-04: whatever path writes the
            -- offer, the remaining count never goes below zero or above the total
            CONSTRAINT offers_remaining_within_count CHECK (remaining BETWEEN 0 AND bundle_count),
            -- Invariant И-3, the part a row can check: the length of the window.
            -- «Same local day» needs the time zone of the point, another table:
            -- the aggregate checks it (Offer, PickupWindow)
            CONSTRAINT offers_window_length
                CHECK (window_ends_at - window_starts_at
                       BETWEEN interval '15 minutes' AND interval '4 hours'),
            CONSTRAINT offers_status_allowed CHECK (status IN ('active', 'withdrawn')),
            CONSTRAINT offers_withdrawn_at_consistent
                CHECK ((status = 'withdrawn') = (withdrawn_at IS NOT NULL))
        )
    """)

    op.execute("""
        CREATE TABLE bookings (
            id             uuid        PRIMARY KEY,
            offer_id       uuid        NOT NULL,
            bakery_id      uuid        NOT NULL,
            buyer_id       uuid        NOT NULL,
            bundle_count   integer     NOT NULL,
            pickup_code    text        NOT NULL,
            status         text        NOT NULL DEFAULT 'created',
            created_at     timestamptz NOT NULL,
            issued_at      timestamptz,
            issued_by      uuid,
            cancelled_at   timestamptz,
            cancelled_by   uuid,
            cancel_reason  text,

            CONSTRAINT bookings_offer_fk
                FOREIGN KEY (offer_id, bakery_id) REFERENCES offers (id, bakery_id)
                ON DELETE RESTRICT,
            -- Bookings are history (BR-02, FR-11): an account with bookings is
            -- disabled, not deleted
            CONSTRAINT bookings_buyer_fk
                FOREIGN KEY (buyer_id) REFERENCES accounts (id) ON DELETE RESTRICT,
            -- The fact of issue or cancellation outlives the staff account
            CONSTRAINT bookings_issued_by_fk
                FOREIGN KEY (issued_by) REFERENCES accounts (id) ON DELETE SET NULL,
            CONSTRAINT bookings_cancelled_by_fk
                FOREIGN KEY (cancelled_by) REFERENCES accounts (id) ON DELETE SET NULL,

            -- Invariant И-6
            CONSTRAINT bookings_bundle_count_range CHECK (bundle_count BETWEEN 1 AND 3),
            -- NFR-03: six characters, no 0, O, 1, I, L
            CONSTRAINT bookings_pickup_code_shape
                CHECK (pickup_code ~ '^[ABCDEFGHJKMNPQRSTUVWXYZ2-9]{6}$'),
            -- Stored states only: «not_collected» is read from the window (ADR-0005)
            CONSTRAINT bookings_status_allowed
                CHECK (status IN ('created', 'issued',
                                  'cancelled_by_buyer', 'cancelled_by_bakery')),
            -- Invariant И-11: an issued booking has its moment, a cancelled one its moment
            CONSTRAINT bookings_issued_at_consistent
                CHECK ((status = 'issued') = (issued_at IS NOT NULL)),
            CONSTRAINT bookings_cancelled_at_consistent
                CHECK ((status IN ('cancelled_by_buyer', 'cancelled_by_bakery'))
                       = (cancelled_at IS NOT NULL)),
            -- FR-14: the bakery names a reason when it cancels
            CONSTRAINT bookings_bakery_cancellation_has_reason
                CHECK (status <> 'cancelled_by_bakery' OR cancel_reason IS NOT NULL)
        )
    """)

    # Rules between rows. A CHECK sees one row; a partial unique index sees all
    # rows in state «created». The code checks both rules first, for a clear
    # answer; the index stops the race of two concurrent requests that both
    # passed the check.

    # AC-03.6: one created booking of a buyer per offer
    op.execute("""
        CREATE UNIQUE INDEX bookings_one_active_per_buyer
            ON bookings (offer_id, buyer_id)
            WHERE status = 'created'
    """)
    # NFR-03: a pickup code is unique among the created bookings of a bakery
    op.execute("""
        CREATE UNIQUE INDEX bookings_pickup_code_unique
            ON bookings (bakery_id, pickup_code)
            WHERE status = 'created'
    """)


def downgrade() -> None:
    # Reverse order of creation: tables that refer first. Indexes go with them.
    op.execute("DROP TABLE bookings")
    op.execute("DROP TABLE offers")
    op.execute("DROP TABLE pickup_points")
    op.execute("DROP TABLE bakeries")
    op.execute("DROP TABLE accounts")
