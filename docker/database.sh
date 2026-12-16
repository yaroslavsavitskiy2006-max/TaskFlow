#!/bin/sh
set -eu
# First launch creates independent, persistent random values in a named volume.
random_hex() {
    od -An -N 40 -t x1 /dev/urandom | tr -d ' \n'
}
umask 077
for name in db_password jwt_secret; do
    file="/run/taskflow/$name"
    if [ ! -s "$file" ]; then
        random_hex > "$file.tmp"
        chown 10001:10001 "$file.tmp"
        mv "$file.tmp" "$file"
    fi
done
# Only the database container initializes the postgres superuser.
# Its local maintenance interface is the PostgreSQL Unix socket.
export POSTGRES_PASSWORD="$(random_hex)"
export APP_DB_PASSWORD="$(cat /run/taskflow/db_password)"
exec /usr/local/bin/docker-entrypoint.sh postgres
