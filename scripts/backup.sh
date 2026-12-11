#!/bin/bash

# ============================================
# PMS Backup Script
# Backs up the PostgreSQL database and media files (no Docker).
# The real work is in backup-automated.sh; this keeps the old entry point.
#
# Usage:  sudo bash scripts/backup.sh
# Cron:   deploy/cron/pms-backup (install to /etc/cron.d/pms-backup, see DEPLOYMENT.md)
# Restore: sudo bash scripts/restore.sh [YYYY-MM-DD]
# ============================================

exec bash "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/backup-automated.sh" "$@"
