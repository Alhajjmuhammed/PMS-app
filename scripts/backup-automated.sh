#!/bin/bash
#
# Hotel PMS - Automated Backup Script
# Backs up the PostgreSQL database and the media files (guest ID documents,
# registration cards, signatures, photos ...).
#
# Usage (as root):  bash /opt/pms/scripts/backup-automated.sh
# Scheduled by:     deploy/cron/pms-backup  (installed to /etc/cron.d/pms-backup)
# Check a backup:   bash /opt/pms/scripts/backup-verify.sh
# Restore:          bash /opt/pms/scripts/restore.sh [YYYY-MM-DD|latest|list]
#
# Settings (environment variables, all optional):
#   BACKUP_DIR             default /var/backups/hotel_pms
#   BACKUP_RETENTION_DAYS  default 30
#   BACKUP_EMAIL           send a mail on success/failure (needs `mail`)
# Database settings are read from backend/.env (DB_NAME, DB_USER, DB_PASSWORD,
# DB_HOST, DB_PORT), the same file the app uses.
#
# Backups contain guest personal data: every directory is created 700 and
# every file 600 (root only).
#

set -Eeuo pipefail
umask 077

# =============================================================================
# CONFIGURATION
# =============================================================================

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
ENV_FILE="$PROJECT_ROOT/backend/.env"

# Read one KEY=value from the .env (safe for values with spaces/quotes)
env_get() {
    [ -f "$ENV_FILE" ] || return 0
    grep -E "^$1=" "$ENV_FILE" | tail -1 | cut -d= -f2- | tr -d "\"'" || true
}

BACKUP_DIR="${BACKUP_DIR:-/var/backups/hotel_pms}"
BACKUP_RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
TIMESTAMP=$(date +"%Y%m%d_%H%M%S")
DATE_DIR=$(date +"%Y-%m-%d")

DB_NAME="$(env_get DB_NAME)"; DB_NAME="${DB_NAME:-pms_db}"
DB_USER="$(env_get DB_USER)"; DB_USER="${DB_USER:-pms_user}"
DB_HOST="$(env_get DB_HOST)"; DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="$(env_get DB_PORT)"; DB_PORT="${DB_PORT:-5432}"
DB_PASSWORD="$(env_get DB_PASSWORD)"

MEDIA_DIR="$PROJECT_ROOT/backend/media"
DB_BACKUP_DIR="$BACKUP_DIR/database/$DATE_DIR"
MEDIA_BACKUP_DIR="$BACKUP_DIR/media/$DATE_DIR"
DB_BACKUP_FILE="$DB_BACKUP_DIR/${DB_NAME}_${TIMESTAMP}.sql.gz"
MEDIA_BACKUP_FILE="$MEDIA_BACKUP_DIR/media_${TIMESTAMP}.tar.gz"
LOG_FILE="$BACKUP_DIR/backup.log"

# The log lives inside BACKUP_DIR, so it must exist before the first log line
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

# =============================================================================
# FUNCTIONS
# =============================================================================

log() {
    echo "[$(date +'%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG_FILE"
}

send_notification() {
    local STATUS=$1
    local MESSAGE=$2
    if command -v mail &> /dev/null && [ -n "${BACKUP_EMAIL:-}" ]; then
        echo "$MESSAGE" | mail -s "Hotel PMS Backup $STATUS" "$BACKUP_EMAIL" || true
    fi
    logger -t hotel_pms_backup "$STATUS: $MESSAGE" || true
}

error_exit() {
    log "ERROR: $1"
    send_notification "FAILED" "$1"
    exit 1
}

# Any unexpected failure (set -e) is reported too, and a half-written dump
# is removed so it can't be mistaken for a good backup.
on_error() {
    local line=$1
    rm -f "${DB_BACKUP_FILE}.partial" "${MEDIA_BACKUP_FILE}.partial"
    log "ERROR: backup failed (line $line)"
    send_notification "FAILED" "Backup failed on $(hostname) (line $line). See $LOG_FILE"
}
trap 'on_error $LINENO' ERR

create_backup_dirs() {
    log "Creating backup directories..."
    mkdir -p "$DB_BACKUP_DIR" "$MEDIA_BACKUP_DIR"
    chmod 700 "$BACKUP_DIR/database" "$BACKUP_DIR/media" "$DB_BACKUP_DIR" "$MEDIA_BACKUP_DIR"
    touch "$LOG_FILE"
    chmod 600 "$LOG_FILE"
}

backup_database() {
    log "Starting database backup ($DB_NAME on $DB_HOST:$DB_PORT as $DB_USER)..."

    # Write to .partial and rename only when pg_dump AND gzip succeeded
    # (pipefail makes a pg_dump failure fail the whole pipeline).
    PGPASSWORD="$DB_PASSWORD" pg_dump -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" \
        --no-owner --no-acl --clean --if-exists \
        | gzip > "${DB_BACKUP_FILE}.partial"
    chmod 600 "${DB_BACKUP_FILE}.partial"
    # pg_dump writes "dump complete" last; a dump cut short won't have it.
    # Checked before the rename so a bad dump never becomes "latest".
    if ! gzip -t "${DB_BACKUP_FILE}.partial" \
        || ! gunzip -c "${DB_BACKUP_FILE}.partial" | tail -n 5 | grep -F "PostgreSQL database dump complete" > /dev/null; then
        rm -f "${DB_BACKUP_FILE}.partial"
        error_exit "Database dump is corrupted or incomplete; previous backups were kept."
    fi
    mv "${DB_BACKUP_FILE}.partial" "$DB_BACKUP_FILE"

    log "Database backup completed: $DB_BACKUP_FILE ($(du -h "$DB_BACKUP_FILE" | cut -f1))"
    ln -sfn "$DB_BACKUP_FILE" "$BACKUP_DIR/database/latest.sql.gz"
}

backup_media() {
    log "Starting media files backup ($MEDIA_DIR)..."

    if [ -d "$MEDIA_DIR" ] && [ -n "$(ls -A "$MEDIA_DIR")" ]; then
        tar -czf "${MEDIA_BACKUP_FILE}.partial" -C "$MEDIA_DIR" .
        chmod 600 "${MEDIA_BACKUP_FILE}.partial"
        mv "${MEDIA_BACKUP_FILE}.partial" "$MEDIA_BACKUP_FILE"
        log "Media backup completed: $MEDIA_BACKUP_FILE ($(du -h "$MEDIA_BACKUP_FILE" | cut -f1))"
        ln -sfn "$MEDIA_BACKUP_FILE" "$BACKUP_DIR/media/latest.tar.gz"
    else
        log "No media files to backup (directory empty or doesn't exist)"
    fi
}

verify_backup() {
    log "Verifying backup integrity..."
    gzip -t "$DB_BACKUP_FILE" || error_exit "Database backup is corrupted: $DB_BACKUP_FILE"
    log "Database backup verification: OK"
    if [ -f "$MEDIA_BACKUP_FILE" ]; then
        gzip -t "$MEDIA_BACKUP_FILE" || error_exit "Media backup is corrupted: $MEDIA_BACKUP_FILE"
        log "Media backup verification: OK"
    fi
}

cleanup_old_backups() {
    log "Cleaning up backups older than $BACKUP_RETENTION_DAYS days..."
    find "$BACKUP_DIR/database" -type f -name "*.sql.gz" -mtime +"$BACKUP_RETENTION_DAYS" -delete
    find "$BACKUP_DIR/media" -type f -name "*.tar.gz" -mtime +"$BACKUP_RETENTION_DAYS" -delete
    # leftovers of interrupted runs
    find "$BACKUP_DIR/database" "$BACKUP_DIR/media" -type f -name "*.partial" -mtime +1 -delete
    find "$BACKUP_DIR/database" "$BACKUP_DIR/media" -mindepth 1 -type d -empty -delete
    log "Cleanup completed."
}

# =============================================================================
# MAIN EXECUTION
# =============================================================================

log "=========================================="
log "Hotel PMS Backup Started"
log "=========================================="

if ! command -v pg_dump &> /dev/null; then
    error_exit "pg_dump not found. Please install PostgreSQL client tools."
fi
[ -n "$DB_PASSWORD" ] || log "WARNING: DB_PASSWORD not found in $ENV_FILE (relying on ~/.pgpass or peer auth)"

create_backup_dirs
backup_database
backup_media
verify_backup
cleanup_old_backups

TOTAL_SIZE=$(du -sh "$BACKUP_DIR" | cut -f1)

log "=========================================="
log "Backup completed successfully!"
log "Total size of all kept backups: $TOTAL_SIZE"
log "Location: $BACKUP_DIR/{database,media}/$DATE_DIR"
log "=========================================="

send_notification "SUCCESS" "Backup completed. Size: $TOTAL_SIZE, Location: $BACKUP_DIR"

exit 0
