#!/usr/bin/env bash
set -Eeuo pipefail

usage() {
  printf 'Usage: %s <custom-format.dump> --confirm-replace\n' "$0" >&2
  exit 2
}

[[ $# -eq 2 && "$2" == "--confirm-replace" ]] || usage

archive="$1"
if [[ ! -f "$archive" ]]; then
  printf 'Backup archive not found: %s\n' "$archive" >&2
  exit 1
fi
archive="$(cd -- "$(dirname -- "$archive")" && pwd)/$(basename -- "$archive")"

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

compose_file="$repo_root/docker-compose.yml"
running_services="$(docker compose -f "$compose_file" ps --status running --services)"
if grep -Fxq backend <<< "$running_services"; then
  printf 'Stop the backend before restoring: docker compose stop backend\n' >&2
  exit 1
fi

docker compose -f "$compose_file" exec -T postgres \
  pg_restore --list < "$archive" > /dev/null

printf 'Replacing PostgreSQL database contents from %s\n' "$archive"
docker compose -f "$compose_file" exec -T postgres \
  sh -ec 'PGPASSWORD="$POSTGRES_PASSWORD" exec pg_restore --single-transaction --clean --if-exists --no-owner --no-acl --exit-on-error --username="$POSTGRES_USER" --dbname="$POSTGRES_DB"' \
  < "$archive"
printf 'Restore completed.\n'
