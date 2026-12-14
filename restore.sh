#!/bin/sh
set -eu
test -s "$1"
test "${2:-}" = CONFIRM
sh backup.sh
docker compose stop web api
docker compose exec -T db sh -c 'MYSQL_PWD="$MARIADB_PASSWORD" mariadb -u waiting waiting' < "$1"
echo 'Disable ALLOW_LIVE before starting api and web. Check submission history after restore.'
