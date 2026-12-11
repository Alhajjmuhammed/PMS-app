#!/usr/bin/env bash
# ============================================================================
# Hotel PMS - one-time server setup (Ubuntu/Debian, no Docker)
#
# Designed for a SHARED server that already hosts other projects:
#   * pre-flight checks abort BEFORE any change if something conflicts
#   * only installs apt packages that are missing (never upgrades existing ones)
#   * uses a private Node.js in /opt/pms/.node (system Node is untouched)
#   * own Linux user, own Postgres role+database, own Redis DB numbers,
#     own nginx site file, own systemd services (pms-*)
#
# Usage (as root, with the code already in /opt/pms):
#   bash /opt/pms/deploy/setup-server.sh            # pre-flight + setup
#   bash /opt/pms/deploy/setup-server.sh --check    # pre-flight only, changes nothing
# ============================================================================
set -euo pipefail

WEB_DOMAIN="${WEB_DOMAIN:-pms.easyfixsoft.com}"
API_DOMAIN="${API_DOMAIN:-pmsapi.easyfixsoft.com}"
APP_DIR="${APP_DIR:-/opt/pms}"
APP_USER="pms"
API_PORT="${API_PORT:-8010}"
WEB_PORT="${WEB_PORT:-3010}"
DB_NAME="${DB_NAME:-pms_db}"
DB_USER="${DB_USER:-pms_user}"
REDIS_BROKER_DB="${REDIS_BROKER_DB:-10}"
REDIS_CACHE_DB="${REDIS_CACHE_DB:-11}"
TIME_ZONE="${TIME_ZONE:-UTC}"
NODE_VERSION="${NODE_VERSION:-20.18.1}"
NGINX_SITE="/etc/nginx/sites-available/pms"
SERVICES=(pms-backend pms-web pms-celery-worker pms-celery-beat)

ok()   { echo -e "\033[0;32m[ok]\033[0m $*"; }
warn() { echo -e "\033[1;33m[warn]\033[0m $*"; }
fail() { echo -e "\033[0;31m[STOP]\033[0m $*"; exit 1; }
port_in_use() { ss -ltnH "( sport = :$1 )" | grep -q .; }
pkg_installed() { dpkg -s "$1" >/dev/null 2>&1; }

[ "$(id -u)" -eq 0 ] || fail "Run as root."
[ -f "$APP_DIR/backend/manage.py" ] || fail "Code not found in $APP_DIR (upload the project first)."

# ----------------------------------------------------------------------------
# 1. Pre-flight: detect anything that could clash with existing projects
# ----------------------------------------------------------------------------
echo "== Pre-flight checks =="
problems=0
first_install=1
[ -f /etc/systemd/system/pms-backend.service ] && first_install=0

for p in "$API_PORT" "$WEB_PORT"; do
    if port_in_use "$p" && [ "$first_install" -eq 1 ]; then
        warn "Port $p is already used by: $(ss -ltnpH "( sport = :$p )" | sed 's/.*users://')"
        problems=$((problems + 1))
    fi
done

if [ -d /etc/nginx ]; then
    for d in "$WEB_DOMAIN" "$API_DOMAIN"; do
        other=$(grep -rlE "server_name[^;]*[[:space:]]${d//./\\.}([[:space:];]|$)" /etc/nginx/sites-enabled/ /etc/nginx/conf.d/ 2>/dev/null | grep -v "/pms$" || true)
        [ -n "$other" ] && { warn "$d is already configured in: $other"; problems=$((problems + 1)); }
    done
fi

if ! pkg_installed nginx && port_in_use 80; then
    warn "Port 80 is used by something other than apt nginx ($(ss -ltnpH '( sport = :80 )' | sed 's/.*users://')). Needs a manual decision."
    problems=$((problems + 1))
fi
if ! pkg_installed postgresql && port_in_use 5432; then
    warn "Port 5432 is used by a Postgres that isn't the apt package (Docker?). Needs a manual decision."
    problems=$((problems + 1))
fi
if ! pkg_installed redis-server && port_in_use 6379; then
    warn "Port 6379 is used by a Redis that isn't the apt package (Docker?). Needs a manual decision."
    problems=$((problems + 1))
fi
if command -v redis-cli >/dev/null && port_in_use 6379; then
    if redis-cli ping 2>&1 | grep -q NOAUTH; then
        warn "Redis requires a password; set REDIS_PASSWORD handling manually."
        problems=$((problems + 1))
    else
        for db in "$REDIS_BROKER_DB" "$REDIS_CACHE_DB"; do
            n=$(redis-cli -n "$db" dbsize 2>/dev/null || echo 0)
            if [ "$n" != "0" ] && [ "$first_install" -eq 1 ]; then
                warn "Redis DB $db already holds $n keys (another project?). Pick other REDIS_*_DB numbers."
                problems=$((problems + 1))
            fi
        done
    fi
fi

if [ "$problems" -gt 0 ]; then
    fail "$problems conflict(s) found. Nothing was changed."
fi
ok "No conflicts with existing services."
[ "${1:-}" = "--check" ] && { ok "Check-only mode: nothing changed."; exit 0; }

# ----------------------------------------------------------------------------
# 2. System packages (missing ones only)
# ----------------------------------------------------------------------------
echo "== Packages =="
need=()
for p in python3 python3-venv python3-dev build-essential libpq-dev \
         postgresql redis-server nginx curl; do
    pkg_installed "$p" || need+=("$p")
done
# Reuse any existing certbot (snap/pip installs aren't visible to dpkg); a second
# copy would add a competing renewal timer for the other sites' certificates.
command -v certbot >/dev/null || need+=(certbot python3-certbot-nginx)
if [ "${#need[@]}" -gt 0 ]; then
    apt-get update -qq
    DEBIAN_FRONTEND=noninteractive apt-get install -y --no-upgrade "${need[@]}"
    ok "Installed: ${need[*]}"
else
    ok "All packages already present."
fi

# ----------------------------------------------------------------------------
# 3. App user, private Node.js, log dir
# ----------------------------------------------------------------------------
id "$APP_USER" >/dev/null 2>&1 || useradd --system --home-dir "$APP_DIR" --shell /usr/sbin/nologin "$APP_USER"

if [ ! -x "$APP_DIR/.node/bin/node" ]; then
    arch=$(uname -m); [ "$arch" = "x86_64" ] && arch=x64; [ "$arch" = "aarch64" ] && arch=arm64
    curl -fsSL "https://nodejs.org/dist/v${NODE_VERSION}/node-v${NODE_VERSION}-linux-${arch}.tar.xz" -o /tmp/pms-node.tar.xz
    mkdir -p "$APP_DIR/.node"
    tar -xJf /tmp/pms-node.tar.xz -C "$APP_DIR/.node" --strip-components=1
    rm -f /tmp/pms-node.tar.xz
fi
ok "Private Node: $("$APP_DIR/.node/bin/node" --version)"

mkdir -p /var/log/hotel_pms "$APP_DIR/backend/media" "$APP_DIR/backend/staticfiles" "$APP_DIR/backend/logs"
chown -R "$APP_USER:$APP_USER" "$APP_DIR" /var/log/hotel_pms

# ----------------------------------------------------------------------------
# 4. PostgreSQL role + database (only ours)
# ----------------------------------------------------------------------------
echo "== Database =="
ENV_FILE="$APP_DIR/backend/.env"
if [ -f "$ENV_FILE" ]; then
    DB_PASSWORD=$(grep -E '^DB_PASSWORD=' "$ENV_FILE" | cut -d= -f2-)
else
    DB_PASSWORD=$(openssl rand -hex 24)
fi
if ! sudo -u postgres psql -tAc "SELECT 1 FROM pg_roles WHERE rolname='$DB_USER'" | grep -q 1; then
    sudo -u postgres psql -c "CREATE ROLE $DB_USER LOGIN PASSWORD '$DB_PASSWORD';"
fi
if ! sudo -u postgres psql -tAc "SELECT 1 FROM pg_database WHERE datname='$DB_NAME'" | grep -q 1; then
    sudo -u postgres createdb -O "$DB_USER" "$DB_NAME"
fi
ok "Database $DB_NAME ready."

# ----------------------------------------------------------------------------
# 5. Environment files (created once, never overwritten)
# ----------------------------------------------------------------------------
if [ ! -f "$ENV_FILE" ]; then
    cat > "$ENV_FILE" <<EOF
DJANGO_SETTINGS_MODULE=config.settings.production
DJANGO_ENV=production
DJANGO_SECRET_KEY=$(openssl rand -base64 48 | tr -d '\n=+/')
DEBUG=False
ENVIRONMENT=production
TIME_ZONE=$TIME_ZONE
ALLOWED_HOSTS=$API_DOMAIN,localhost,127.0.0.1
CSRF_TRUSTED_ORIGINS=https://$API_DOMAIN,https://$WEB_DOMAIN
CORS_ALLOWED_ORIGINS=https://$WEB_DOMAIN

DB_NAME=$DB_NAME
DB_USER=$DB_USER
DB_PASSWORD=$DB_PASSWORD
DB_HOST=localhost
DB_PORT=5432
DB_SSLMODE=disable

REDIS_URL=redis://127.0.0.1:6379/$REDIS_CACHE_DB
CELERY_BROKER_URL=redis://127.0.0.1:6379/$REDIS_BROKER_DB
CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/$REDIS_BROKER_DB

EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.gmail.com
EMAIL_PORT=587
EMAIL_USE_TLS=True
EMAIL_HOST_USER=
EMAIL_HOST_PASSWORD=
DEFAULT_FROM_EMAIL="Hotel PMS <noreply@$WEB_DOMAIN>"
EOF
    chmod 600 "$ENV_FILE"
    ok "Created $ENV_FILE (fill in EMAIL_* later)."
fi
[ -f "$APP_DIR/web/.env.production" ] || echo "NEXT_PUBLIC_API_URL=https://$API_DOMAIN" > "$APP_DIR/web/.env.production"
chown "$APP_USER:$APP_USER" "$ENV_FILE" "$APP_DIR/web/.env.production"

# ----------------------------------------------------------------------------
# 6. Build backend + web (as the app user)
# ----------------------------------------------------------------------------
echo "== Build =="
bash "$APP_DIR/scripts/deploy.sh" --no-restart

# ----------------------------------------------------------------------------
# 7. systemd services
# ----------------------------------------------------------------------------
echo "== Services =="
for s in "${SERVICES[@]}"; do
    install -m 644 "$APP_DIR/deploy/systemd/$s.service" "/etc/systemd/system/$s.service"
done
systemctl daemon-reload
systemctl enable --now "${SERVICES[@]}"
ok "Services running: ${SERVICES[*]}"

# Daily database + media backups (see DEPLOYMENT.md, "Backups")
if [ ! -f /etc/cron.d/pms-backup ]; then
    install -m 644 -o root -g root "$APP_DIR/deploy/cron/pms-backup" /etc/cron.d/pms-backup
    ok "Backups scheduled (/etc/cron.d/pms-backup)."
fi

# ----------------------------------------------------------------------------
# 8. nginx site (only our file; validated before reload)
# ----------------------------------------------------------------------------
echo "== Nginx =="
if [ ! -f "$NGINX_SITE" ]; then
    sed -e "s/pmsapi\.easyfixsoft\.com/$API_DOMAIN/g" -e "s/pms\.easyfixsoft\.com/$WEB_DOMAIN/g" \
        "$APP_DIR/deploy/nginx/pms.conf" > "$NGINX_SITE"
fi
ln -sf "$NGINX_SITE" /etc/nginx/sites-enabled/pms
if nginx -t 2>/dev/null; then
    systemctl reload nginx
    ok "nginx reloaded with the PMS site."
else
    rm -f /etc/nginx/sites-enabled/pms
    nginx -t || true
    fail "nginx config test failed; PMS site disabled again, other sites untouched."
fi

echo
ok "Setup complete. Next:"
echo "  1. HTTPS:      certbot --nginx -d $WEB_DOMAIN -d $API_DOMAIN"
echo "  2. Admin user: cd $APP_DIR/backend && sudo -u $APP_USER DJANGO_SETTINGS_MODULE=config.settings.production venv/bin/python manage.py createsuperuser"
echo "  3. Check:      bash $APP_DIR/scripts/health-check.sh"
