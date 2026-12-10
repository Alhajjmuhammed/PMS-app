#!/bin/bash

# ============================================
# PMS Backup Script
# Backs up the PostgreSQL database and media files (no Docker).
# The real work is in backup-automated.sh; this keeps the old entry point.
#
# Usage:  sudo bash scripts/backup.sh
# Cron:   0 2 * * * /opt/pms/scripts/backup.sh >> /var/log/hotel_pms/backup.log 2>&1
# Restore: sudo bash scripts/restore.sh [YYYY-MM-DD]
# ============================================

exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/backup-automated.sh" "$@"
