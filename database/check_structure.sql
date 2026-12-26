-- Read-only inspection; works on an empty or populated schema.
SELECT schema_name FROM information_schema.schemata
WHERE schema_name IN ('core', 'analytics') ORDER BY schema_name;

SELECT table_name, ordinal_position, column_name, data_type,
       character_maximum_length, numeric_precision, numeric_scale, is_nullable
FROM information_schema.columns
WHERE table_schema = 'core' ORDER BY table_name, ordinal_position;

SELECT conrelid::regclass AS table_name, conname, contype,
       pg_get_constraintdef(oid) AS definition
FROM pg_constraint WHERE connamespace = 'core'::regnamespace
ORDER BY conrelid::regclass::text, contype, conname;

SELECT tablename, indexname, indexdef FROM pg_indexes
WHERE schemaname = 'core' ORDER BY tablename, indexname;
