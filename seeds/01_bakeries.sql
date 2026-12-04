-- Bakeries and their pickup points for development and tests. Identifiers are
-- fixed: examples in the documentation and in the API description refer to them.
-- Loading twice changes nothing (ON CONFLICT DO NOTHING).
INSERT INTO bakeries (id, name) VALUES
    ('b0000000-0000-4000-8000-000000000001', 'Колосок'),
    ('b0000000-0000-4000-8000-000000000002', 'Хлебница')
ON CONFLICT (id) DO NOTHING;

INSERT INTO pickup_points (id, bakery_id, address, latitude, longitude, time_zone) VALUES
    ('d0000000-0000-4000-8000-000000000001', 'b0000000-0000-4000-8000-000000000001',
     'Омск, ул. Ленина, 10', 54.984857, 73.367127, 'Asia/Omsk'),
    ('d0000000-0000-4000-8000-000000000002', 'b0000000-0000-4000-8000-000000000002',
     'Омск, пр. Мира, 11', 55.026402, 73.290436, 'Asia/Omsk')
ON CONFLICT (id) DO NOTHING;
