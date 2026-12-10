#!/bin/bash

# ============================================
# PMS Deployment Verification Script (no Docker)
# Run from the project root to check the deploy files are in place.
# ============================================

set -e

# Colors
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m'

log_ok() {
    echo -e "${GREEN}✓ $1${NC}"
}

log_warn() {
    echo -e "${YELLOW}⚠ $1${NC}"
}

log_error() {
    echo -e "${RED}✗ $1${NC}"
}

echo "================================"
echo "PMS Deployment Verification"
echo "================================"
echo ""

echo "Checking required files..."

required_files=(
    "backend/requirements.txt"
    "backend/requirements.production.txt"
    "backend/manage.py"
    "web/package.json"
    "deploy/setup-server.sh"
    "deploy/nginx/pms.conf"
    "deploy/systemd/pms-backend.service"
    "deploy/systemd/pms-web.service"
    "deploy/systemd/pms-celery-worker.service"
    "deploy/systemd/pms-celery-beat.service"
    "scripts/deploy.sh"
    "scripts/backup.sh"
    "scripts/health-check.sh"
    ".env.production.example"
    "DEPLOYMENT.md"
)

missing_files=0
for file in "${required_files[@]}"; do
    if [ -f "$file" ]; then
        log_ok "Found: $file"
    else
        log_error "Missing: $file"
        missing_files=$((missing_files + 1))
    fi
done

echo ""
echo "Checking line endings (CRLF breaks bash/systemd on Linux)..."

crlf=0
for file in deploy/setup-server.sh deploy/systemd/*.service deploy/nginx/pms.conf scripts/*.sh; do
    if grep -q $'\r' "$file"; then
        log_error "CRLF line endings: $file"
        crlf=$((crlf + 1))
    fi
done
[ $crlf -eq 0 ] && log_ok "All server files use LF"

echo ""
echo "Checking local tools..."

if command -v python3 &> /dev/null; then
    log_ok "Python is installed ($(python3 --version | cut -d' ' -f2))"
else
    log_warn "Python 3 is not installed"
fi

if command -v node &> /dev/null; then
    log_ok "Node.js is installed ($(node --version))"
else
    log_warn "Node.js is not installed"
fi

echo ""
echo "================================"
echo "Verification Summary"
echo "================================"

if [ $missing_files -eq 0 ] && [ $crlf -eq 0 ]; then
    log_ok "Deploy files ready"
else
    log_error "$missing_files missing file(s), $crlf file(s) with CRLF"
    exit 1
fi

echo ""
echo "Next steps: see DEPLOYMENT.md"
echo ""
