#!/bin/sh
set -eu
umask 077
docker compose exec -T db sh -c 'MYSQL_PWD="$MARIADB_PASSWORD" mariadb-dump --single-transaction --no-tablespaces -u waiting waiting' > "waiting-$(date +%Y%m%d-%H%M%S).bak"
