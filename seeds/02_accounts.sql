-- Accounts for development and tests: two buyers and the staff of both bakeries.
-- Passwords are stored as Argon2id hashes only; the plain development passwords are in
-- seeds/README.md (local use only). Addresses are in the reserved example.com domain.
-- DO UPDATE: a database loaded before lab 4B, without hashes, gets them on a reload.
INSERT INTO accounts (id, email, kind, password_hash) VALUES
    ('a0000000-0000-4000-8000-000000000001', 'buyer1@example.com', 'buyer',
     '$argon2id$v=19$m=65536,t=3,p=4$uZcyk1DjdZz9ic6aw7p0Eg$VUqGHYw5TRiiWJMdcTarq1zW5/CKeEhDPzwshjYcFLQ'),
    ('a0000000-0000-4000-8000-000000000002', 'buyer2@example.com', 'buyer',
     '$argon2id$v=19$m=65536,t=3,p=4$uKZEwk7aZBVgkrJE+K06yQ$zv9ho6BMPjOn7IqZ8mfVOAuSMwm2PQiT+vnwe2iN1uY'),
    ('a0000000-0000-4000-8000-000000000011', 'admin@kolosok.example.com', 'staff',
     '$argon2id$v=19$m=65536,t=3,p=4$8FzIJRZH2vJG5B3ZUMhINQ$s1DTXwvTm0CIoRDFK53WXDHTFrOkYG+1lR5cad6gTJc'),
    ('a0000000-0000-4000-8000-000000000012', 'seller@kolosok.example.com', 'staff',
     '$argon2id$v=19$m=65536,t=3,p=4$4JDvQXlzP45Eu98H07DfiA$Tn7Qa1p8/NkTZWN1Gm/vgxL9YhbAQ2iq/FD7ooY+4ys'),
    ('a0000000-0000-4000-8000-000000000021', 'admin@hlebnitsa.example.com', 'staff',
     '$argon2id$v=19$m=65536,t=3,p=4$BzGep9toVS9zcCSSQzjPwA$8pYRK90HV97K7oXfUyIhhJgWL28e9RIB+SZ+NtkGS6I')
ON CONFLICT (id) DO UPDATE SET password_hash = EXCLUDED.password_hash;

INSERT INTO staff_members (bakery_id, account_id, role) VALUES
    ('b0000000-0000-4000-8000-000000000001', 'a0000000-0000-4000-8000-000000000011', 'admin'),
    ('b0000000-0000-4000-8000-000000000001', 'a0000000-0000-4000-8000-000000000012', 'seller'),
    ('b0000000-0000-4000-8000-000000000002', 'a0000000-0000-4000-8000-000000000021', 'admin')
ON CONFLICT DO NOTHING;
