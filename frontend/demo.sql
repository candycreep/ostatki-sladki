-- Optional local catalog. A second run on the same day keeps real stock and bookings.
INSERT INTO bakeries(id,name) VALUES
  ('b9000000-0000-4000-8000-000000000003','Печь и хлеб'),
  ('b9000000-0000-4000-8000-000000000004','Булочная № 5')
ON CONFLICT (id) DO NOTHING;
INSERT INTO pickup_points(id,bakery_id,address,latitude,longitude,time_zone) VALUES
  ('d9000000-0000-4000-8000-000000000003','b9000000-0000-4000-8000-000000000003','Омск, ул. Ленина, 24',54.9802,73.3701,'Asia/Omsk'),
  ('d9000000-0000-4000-8000-000000000004','b9000000-0000-4000-8000-000000000004','Омск, ул. Ленина, 36',54.9761,73.3734,'Asia/Omsk')
ON CONFLICT (id) DO NOTHING;
-- On a fresh browser test stack, cancellation must run even during pickup hours.
\if :{?web_test}
  \set cutoff '00:00'
\else
  \set cutoff '20:30'
\endif
WITH bakery AS (
    SELECT bakery_id, id AS point_id,
           (now() AT TIME ZONE time_zone)::date AS today,
           now() AT TIME ZONE time_zone AS local_now
      FROM pickup_points WHERE id IN ('d0000000-0000-4000-8000-000000000001',
         'd9000000-0000-4000-8000-000000000003','d9000000-0000-4000-8000-000000000004')
), bundles(n, title, contents, price, reduced, quantity) AS (
    VALUES
    (1,'Масляные круассаны','Два классических круассана и один с миндальным кремом',48000,24000,4),
    (2,'Хлеб на закваске','Ржаной хлеб с семечками и пшеничный деревенский батон',39000,19000,3),
    (3,'Булочки с корицей','Три булочки с корицей и сливочной глазурью',54000,27000,5),
    (4,'Ягодные слойки','Две слойки с клубникой и одна с заварным кремом',45000,20000,2),
    (5,'Сытные пирожки','Пирожки с капустой, картофелем и грибами, четыре штуки',40000,18000,6),
    (6,'Шоколадное печенье','Печенье с тёмным шоколадом и два брауни',36000,17000,3)
), batch AS (
    SELECT *, today + (local_now::time >= time :'cutoff')::int AS pickup_day FROM bakery
)
INSERT INTO offers (id,bakery_id,pickup_point_id,title,contents,regular_price_kopecks,
                    reduced_price_kopecks,bundle_count,remaining,window_starts_at,window_ends_at)
SELECT md5('demo-' || pickup_day::text || '-' || n)::uuid,bakery_id,point_id,title,contents,
       price,reduced,quantity,quantity,
       (pickup_day + time '18:00' + n * interval '10 min') AT TIME ZONE 'Asia/Omsk',
       (pickup_day + time '21:00' + n * interval '10 min') AT TIME ZONE 'Asia/Omsk'
FROM batch JOIN bundles ON point_id = CASE
    WHEN n IN (1,4) THEN 'd0000000-0000-4000-8000-000000000001'::uuid
    WHEN n IN (2,5) THEN 'd9000000-0000-4000-8000-000000000003'::uuid
    ELSE 'd9000000-0000-4000-8000-000000000004'::uuid END
ON CONFLICT (id) DO NOTHING;
