#!/bin/sh
# Creates a separate database for automated tests next to the development database.
# Executed by the postgres image only when the data volume is initialized for the first time.
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<EOSQL
CREATE DATABASE "${POSTGRES_DB}_test";
EOSQL
