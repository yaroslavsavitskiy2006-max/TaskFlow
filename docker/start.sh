#!/bin/sh
set -eu
export PGPASSWORD="$(cat /run/taskflow/db_password)"
if [ -z "${JWT_SECRET:-}" ]; then
    export JWT_SECRET="$(cat /run/taskflow/jwt_secret)"
fi
exec "$@"
