#!/bin/bash
#
# Hotel PMS - Restore check
# Proves the latest backup can actually be restored: loads the newest database
# dump into a throw-away database, runs a few sanity queries, drops it again,
# and checks the newest media archive can be read. The live database and
# media folder are never touched.
#
# Usage (as root):  bash /opt/pms/scripts/backup-verify.sh [dump.sql.gz]
# Scheduled weekly by deploy/cron/pms-backup.
#
# Needs local superuser access to Postgres (sudo -u postgres), like
# deploy/setup-server.sh. Exit code 0 = restore OK.
#

set -Eeuo pipefail
umask 077

BACKUP_DIR="${BACKUP_DIR:-/var/backups/hotel_pms}"
CHECK_DB="${CHECK_DB:-pms_restore_check}"
DUMP="${1:-$BACKUP_DIR/database/latest.sql.gz}"
MEDIA_ARCHIVE="$BACKUP_DIR/media/latest.tar.gz"
LOG_FILE="$BACKUP_DIR/backup.log"

log() {
    echo "[$(date +'%Y-%m-%d %H:%M:%S')] restore-check: $1" | tee -a "$LOG_FILE"
}

as_postgres() {
    # run from / so postgres doesn't complain about root's cwd
    (cd / && sudo -u postgres "$@")
}

fail() {
    log "FAILED: $1"
    logger -t hotel_pms_backup "RESTORE CHECK FAILED: $1" || true
    if command -v mail &> /dev/null && [ -n "${BACKUP_EMAIL:-}" ]; then
        echo "$1" | mail -s "Hotel PMS restore check FAILED" "$BACKUP_EMAIL" || true
    fi
    exit 1
}

cleanup() {
    as_postgres dropdb --if-exists "$CHECK_DB" >/dev/null 2>&1 || true
}
trap cleanup EXIT
trap 'fail "unexpected error on line $LINENO"' ERR

[ "$(id -u)" -eq 0 ] || { echo "Run as root."; exit 1; }
[ -d "$BACKUP_DIR" ] || { echo "No backup directory $BACKUP_DIR"; exit 1; }
case "$CHECK_DB" in pms_db|"") fail "refusing to use '$CHECK_DB' as the scratch database";; esac

[ -e "$DUMP" ] || fail "no database dump found at $DUMP"
DUMP="$(readlink -f "$DUMP")"
log "checking $DUMP"

gzip -t "$DUMP" || fail "dump is not a valid gzip file"

cleanup
as_postgres createdb "$CHECK_DB"
if ! gunzip -c "$DUMP" | as_postgres psql -q -X -v ON_ERROR_STOP=1 -d "$CHECK_DB" > /dev/null; then
    fail "psql could not restore $DUMP"
fi

q() { as_postgres psql -X -tA -d "$CHECK_DB" -c "$1"; }

tables=$(q "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'")
migrations=$(q "SELECT count(*) FROM django_migrations")
properties=$(q "SELECT count(*) FROM properties_property")
guests=$(q "SELECT count(*) FROM guests_guest")
reservations=$(q "SELECT count(*) FROM reservations_reservation")

[ "$tables" -gt 20 ] || fail "only $tables tables restored"
[ "$migrations" -gt 0 ] || fail "django_migrations is empty"
log "database OK: $tables tables, $migrations migrations, $properties properties, $guests guests, $reservations reservations"

if [ -e "$MEDIA_ARCHIVE" ]; then
    files=$(tar -tzf "$MEDIA_ARCHIVE" | grep -vc '/$' || true)
    log "media archive OK: $(readlink -f "$MEDIA_ARCHIVE") ($files files)"
else
    log "no media archive yet (nothing uploaded)"
fi

age_days=$(( ( $(date +%s) - $(stat -c %Y "$DUMP") ) / 86400 ))
[ "$age_days" -le 2 ] || fail "newest dump is $age_days days old - is the daily backup running?"

log "restore check PASSED"
