#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo_root"

backup_dir="${BACKUP_DIR:-$repo_root/backups}"
umask 077
mkdir -p "$backup_dir"
chmod 700 "$backup_dir"

timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
backup_file="$backup_dir/restaurant_pos_${timestamp}_$$.dump"
if [[ -e "$backup_file" ]]; then
  printf 'Refusing to overwrite existing backup: %s\n' "$backup_file" >&2
  exit 1
fi

temporary_file="$(mktemp "$backup_dir/.restaurant_pos_${timestamp}.XXXXXX")"
trap 'rm -f "$temporary_file"' EXIT

docker compose -f "$repo_root/docker-compose.yml" exec -T postgres \
  sh -ec 'PGPASSWORD="$POSTGRES_PASSWORD" exec pg_dump --format=custom --no-owner --no-acl --username="$POSTGRES_USER" --dbname="$POSTGRES_DB"' \
  > "$temporary_file"

if [[ ! -s "$temporary_file" ]]; then
  printf 'PostgreSQL produced an empty backup archive.\n' >&2
  exit 1
fi

docker compose -f "$repo_root/docker-compose.yml" exec -T postgres \
  pg_restore --list < "$temporary_file" > /dev/null

chmod 600 "$temporary_file"
mv "$temporary_file" "$backup_file"
trap - EXIT
printf 'Backup created: %s\n' "$backup_file"
