-- Accounts for development and tests: two buyers and the staff of both bakeries.
-- Passwords appear in lab 4B, as Argon2id hashes only. Addresses are in the
-- reserved example.com domain: no real person receives anything.
INSERT INTO accounts (id, email, kind) VALUES
    ('a0000000-0000-4000-8000-000000000001', 'buyer1@example.com',          'buyer'),
    ('a0000000-0000-4000-8000-000000000002', 'buyer2@example.com',          'buyer'),
    ('a0000000-0000-4000-8000-000000000011', 'admin@kolosok.example.com',   'staff'),
    ('a0000000-0000-4000-8000-000000000012', 'seller@kolosok.example.com',  'staff'),
    ('a0000000-0000-4000-8000-000000000021', 'admin@hlebnitsa.example.com', 'staff')
ON CONFLICT (id) DO NOTHING;

INSERT INTO staff_members (bakery_id, account_id, role) VALUES
    ('b0000000-0000-4000-8000-000000000001', 'a0000000-0000-4000-8000-000000000011', 'admin'),
    ('b0000000-0000-4000-8000-000000000001', 'a0000000-0000-4000-8000-000000000012', 'seller'),
    ('b0000000-0000-4000-8000-000000000002', 'a0000000-0000-4000-8000-000000000021', 'admin')
ON CONFLICT DO NOTHING;
