-- Data for the load check of NFR-01, in the volume of its scenario:
-- 30 bakeries, 200 active offers, 2 000 bookings of the day (docs/requirements.md).
-- Two bakeries come from seeds/01_bakeries.sql, 28 more are added here, all in Omsk
-- within a few kilometres of the centre. Moments are relative to now(): the data is
-- «today» whenever the check runs, nothing here ages into a failing date.
--
-- psql -v history_days=365 adds a year of ended offers (200 a day): the volume the
-- table reaches after a year of work, for the comparison of indexes.
-- Loading again adds only the history asked for.
-- Not for a working database: run against the throw-away load environment only.

\if :{?history_days}
\else
  \set history_days 0
\endif

BEGIN;

INSERT INTO bakeries (id, name)
SELECT ('b1000000-0000-4000-8000-' || lpad(n::text, 12, '0'))::uuid, 'Пекарня ' || n
  FROM generate_series(3, 30) AS n
ON CONFLICT (id) DO NOTHING;

-- Points on a grid around the centre (54.985, 73.367): up to about 3 km away
INSERT INTO pickup_points (id, bakery_id, address, latitude, longitude, time_zone)
SELECT ('d1000000-0000-4000-8000-' || lpad(n::text, 12, '0'))::uuid,
       ('b1000000-0000-4000-8000-' || lpad(n::text, 12, '0'))::uuid,
       'Омск, улица ' || n,
       54.985 + ((n % 6) - 3) * 0.008,
       73.367 + ((n / 6) - 2) * 0.012,
       'Asia/Omsk'
  FROM generate_series(3, 30) AS n
ON CONFLICT (id) DO NOTHING;

-- Buyers without a password: they only own bookings here, nobody signs in as them
INSERT INTO accounts (id, email, kind)
SELECT ('a1000000-0000-4000-8000-' || lpad(n::text, 12, '0'))::uuid,
       'load-buyer-' || n || '@example.com', 'buyer'
  FROM generate_series(1, 200) AS n
ON CONFLICT (id) DO NOTHING;

CREATE TEMP TABLE load_bakeries AS
SELECT row_number() OVER (ORDER BY k.id) - 1 AS n, k.id AS bakery_id, p.id AS point_id
  FROM bakeries k JOIN pickup_points p ON p.bakery_id = k.id;

-- 200 active offers of today: 50 bundles each, 10 of them booked
INSERT INTO offers (id, bakery_id, pickup_point_id, title, contents,
                    regular_price_kopecks, reduced_price_kopecks, bundle_count, remaining,
                    window_starts_at, window_ends_at)
SELECT ('c1000000-0000-4000-8000-' || lpad(o::text, 12, '0'))::uuid,
       b.bakery_id, b.point_id, 'Набор ' || o, 'Хлеб и выпечка',
       36000, 15000, 50, 40,
       now() + interval '1 hour', now() + interval '3 hours'
  FROM generate_series(0, 199) AS o
  JOIN load_bakeries b ON b.n = o % 30
ON CONFLICT (id) DO NOTHING;

-- 2 000 bookings of the day, one bundle each; codes are numbers written
-- in the alphabet of NFR-03, so they are unique among the active bookings
INSERT INTO bookings (id, offer_id, bakery_id, buyer_id, bundle_count, pickup_code, created_at)
SELECT ('e1000000-0000-4000-8000-' || lpad(n::text, 12, '0'))::uuid,
       o.id, o.bakery_id,
       ('a1000000-0000-4000-8000-' || lpad(((n % 200) + 1)::text, 12, '0'))::uuid,
       1,
       (SELECT string_agg(substr('ABCDEFGHJKMNPQRSTUVWXYZ23456789',
                                 ((n / (31 ^ k)::bigint) % 31)::int + 1, 1), '' ORDER BY k)
          FROM generate_series(0, 5) AS k),
       now() - interval '1 hour'
  FROM generate_series(0, 1999) AS n
  JOIN offers o ON o.id = ('c1000000-0000-4000-8000-' || lpad((n / 10)::text, 12, '0'))::uuid
ON CONFLICT (id) DO NOTHING;

-- A year of work: offers whose windows ended, 200 a day
INSERT INTO offers (id, bakery_id, pickup_point_id, title, contents,
                    regular_price_kopecks, reduced_price_kopecks, bundle_count, remaining,
                    window_starts_at, window_ends_at)
SELECT gen_random_uuid(), b.bakery_id, b.point_id, 'Набор', 'Хлеб и выпечка',
       36000, 15000, 50, 0,
       now() - d * interval '1 day', now() - d * interval '1 day' + interval '2 hours'
  FROM generate_series(1, :history_days) AS d,
       generate_series(0, 199) AS o
  JOIN load_bakeries b ON b.n = o % 30;

COMMIT;
ANALYZE;

SELECT (SELECT count(*) FROM bakeries) AS bakeries,
       (SELECT count(*) FROM offers WHERE window_ends_at > now()) AS active_offers,
       (SELECT count(*) FROM offers) AS all_offers,
       (SELECT count(*) FROM bookings) AS bookings;
