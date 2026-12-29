#!/bin/sh
psql -v ON_ERROR_STOP=1 --username postgres --dbname quantflow <<'SQL'
\getenv password APP_PASSWORD
CREATE ROLE quantflow LOGIN PASSWORD :'password';
GRANT CREATE, USAGE ON SCHEMA public TO quantflow;
SQL
