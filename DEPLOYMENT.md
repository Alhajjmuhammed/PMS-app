# Deployment (Ubuntu VPS, no Docker)

Target: **https://pms.easyfixsoft.com** (web) and **https://pmsapi.easyfixsoft.com** (API, admin) on a server that already runs other projects.

## What gets installed

Everything the PMS adds is separate from the other projects on the server:

| Piece | Where | Shared with others? |
|---|---|---|
| Code | `/opt/pms` (owned by Linux user `pms`) | No |
| Django API (Gunicorn) | `pms-backend` service, `127.0.0.1:8010` | No |
| Next.js web | `pms-web` service, `127.0.0.1:3010` | No |
| Background jobs | `pms-celery-worker`, `pms-celery-beat` services | No |
| Node.js 20 | `/opt/pms/.node` (private copy; system Node untouched) | No |
| PostgreSQL | database `pms_db`, role `pms_user` | Same Postgres server, own DB |
| Redis | DB numbers 10 (jobs) and 11 (cache) | Same Redis server, own DBs |
| nginx | one new site file: `/etc/nginx/sites-available/pms` | Same nginx, own site |
| Logs | `/var/log/hotel_pms`, `journalctl -u pms-*` | No |

`deploy/setup-server.sh` runs **pre-flight checks first** and stops without changing anything if a port is taken, the domain is already configured, Postgres/Redis/nginx are run by something other than the apt packages (e.g. Docker), Redis needs a password, or Redis DBs 10/11 already hold data. It only installs missing apt packages and never upgrades existing ones.

## First deploy

**1. Upload the code** (from your Windows machine, in the project folder, PowerShell):

```powershell
git ls-files -co --exclude-standard | Where-Object { $_ -notlike 'mobile/*' } | Set-Content -Encoding ascii pms-files.txt
tar -czf pms.tgz -T pms-files.txt
scp pms.tgz root@72.62.51.225:/tmp/pms.tgz
Remove-Item pms.tgz, pms-files.txt
```

**2. On the server** (`ssh root@72.62.51.225`):

```bash
mkdir -p /opt/pms && tar -xzf /tmp/pms.tgz -C /opt/pms && rm /tmp/pms.tgz

# Dry run: checks for conflicts, changes nothing
bash /opt/pms/deploy/setup-server.sh --check

# Real setup. Set your hotel's time zone: the 23:30 night audit runs in it
# (list them with: timedatectl list-timezones)
TIME_ZONE=Europe/London bash /opt/pms/deploy/setup-server.sh
```

**3. HTTPS** (only touches these two domains):

```bash
certbot --nginx -d pms.easyfixsoft.com -d pmsapi.easyfixsoft.com
```

**4. Create the admin user:**

```bash
cd /opt/pms && make createsuperuser
```

**5. Check everything:**

```bash
bash /opt/pms/scripts/health-check.sh
```

**6. Daily backups** (2 AM, to `/var/backups/hotel_pms`, kept 30 days):

```bash
(crontab -l 2>/dev/null; echo "0 2 * * * /opt/pms/scripts/backup.sh >> /var/log/hotel_pms/backup.log 2>&1") | crontab -
```

Then fill in the `EMAIL_*` settings in `/opt/pms/backend/.env` and run `make restart`.

## Updating

Upload the new code the same way (step 1), extract over `/opt/pms`, then:

```bash
bash /opt/pms/scripts/deploy.sh
```

It installs dependencies, migrates, collects static files, rebuilds the web app and restarts the four `pms-*` services. Your `.env` files, uploads (`backend/media`) and database are kept.

If the server has a git clone instead (`git clone ... /opt/pms`), `deploy.sh` runs `git pull` first, and the GitHub Actions "Run workflow" button (with *deploy* ticked) can deploy. It needs the `PRODUCTION_HOST`, `PRODUCTION_USER` and `PRODUCTION_SSH_KEY` secrets.

## Day-to-day

```bash
cd /opt/pms
make status        # are the services running?
make logs          # follow all PMS logs
make restart       # restart PMS only (other projects unaffected)
make backup        # manual backup
bash scripts/restore.sh 2026-11-02   # restore a backup (asks for confirmation)
```

## Removing the PMS completely

These commands only touch PMS pieces:

```bash
systemctl disable --now pms-backend pms-web pms-celery-worker pms-celery-beat
rm /etc/systemd/system/pms-*.service && systemctl daemon-reload
rm /etc/nginx/sites-enabled/pms /etc/nginx/sites-available/pms && nginx -t && systemctl reload nginx
sudo -u postgres dropdb pms_db && sudo -u postgres dropuser pms_user
redis-cli -n 10 flushdb && redis-cli -n 11 flushdb
rm -rf /opt/pms /var/log/hotel_pms && userdel pms
```
