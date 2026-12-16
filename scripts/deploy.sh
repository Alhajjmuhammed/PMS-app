#!/bin/bash

# ============================================
# PMS Deployment Script (no Docker)
# Builds the backend + web app in place and restarts the pms-* services.
#
# Usage (as root, on the server):
#   bash /opt/pms/scripts/deploy.sh               # update + build + restart
#   bash /opt/pms/scripts/deploy.sh --no-restart  # build only (used by setup-server.sh)
# ============================================

set -e  # Exit on error

APP_DIR="${APP_DIR:-/opt/pms}"
APP_USER="pms"
SERVICES=(pms-backend pms-web pms-celery-worker pms-celery-beat)

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Functions
log_info() {
    echo -e "${GREEN}✓ $1${NC}"
}

log_warn() {
    echo -e "${YELLOW}⚠ $1${NC}"
}

log_error() {
    echo -e "${RED}✗ $1${NC}"
}

# Run a command as the app user with production settings
as_app() {
    sudo -u "$APP_USER" env \
        DJANGO_SETTINGS_MODULE=config.settings.production \
        DJANGO_ENV=production \
        PATH="$APP_DIR/.node/bin:$PATH" \
        HOME="$APP_DIR" \
        bash -c "$1"
}

if [ "$(id -u)" -ne 0 ]; then
    log_error "Run as root (sudo bash scripts/deploy.sh)"
    exit 1
fi

if [ ! -f "$APP_DIR/backend/.env" ]; then
    log_error "$APP_DIR/backend/.env not found!"
    log_info "Run deploy/setup-server.sh first (it creates the .env)"
    exit 1
fi

log_info "Starting deployment..."

# Pull latest changes (if using git)
if [ -d "$APP_DIR/.git" ]; then
    log_info "Pulling latest changes from git..."
    as_app "cd $APP_DIR && git pull --ff-only origin main" || log_warn "Git pull failed or not configured"
fi

# Files unpacked by root (DEPLOYMENT.md, "Updating") belong to the app user again
chown -R "$APP_USER:$APP_USER" "$APP_DIR"

# Backend
log_info "Installing backend dependencies..."
as_app "cd $APP_DIR/backend && [ -d venv ] || python3 -m venv venv"
as_app "cd $APP_DIR/backend && venv/bin/pip install -q --upgrade pip && venv/bin/pip install -q -r requirements.production.txt"

# Web frontend. Built before the database is changed: it takes minutes, and the old version that
# still runs cannot take payments once the database has the new columns.
log_info "Building web frontend..."
as_app "cd $APP_DIR/web && npm ci --no-audit --no-fund && npm run build"

log_info "Collecting static files..."
as_app "cd $APP_DIR/backend && venv/bin/python manage.py collectstatic --noinput --clear"

log_info "Running Django deployment checks..."
as_app "cd $APP_DIR/backend && venv/bin/python manage.py check --deploy" || log_warn "Deployment checks have warnings"

log_info "Running database migrations..."
as_app "cd $APP_DIR/backend && venv/bin/python manage.py migrate --noinput"

if [ "$1" = "--no-restart" ]; then
    log_info "Build complete (services not restarted)."
    exit 0
fi

log_info "Restarting services..."
systemctl restart "${SERVICES[@]}"
sleep 3
systemctl --no-pager --lines=0 status "${SERVICES[@]}" | grep -E "●|Active:" || true

log_info "
Deployment successful! 🎉

Access points:
- Web App:     https://pms.easyfixsoft.com
- Admin Panel: https://pmsapi.easyfixsoft.com/admin/
- API:         https://pmsapi.easyfixsoft.com/api/v1/
"
