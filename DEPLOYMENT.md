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

**6. Daily backups** (see [Backups](#backups) below):

```bash
install -m 644 -o root -g root /opt/pms/deploy/cron/pms-backup /etc/cron.d/pms-backup
bash /opt/pms/scripts/backup-automated.sh      # first backup now
bash /opt/pms/scripts/backup-verify.sh         # prove it restores
```

Then fill in the `EMAIL_*` settings in `/opt/pms/backend/.env` and run `make restart`.

## Updating

Upload the new code the same way (step 1), extract over `/opt/pms`, then:

```bash
bash /opt/pms/scripts/deploy.sh
```

It installs dependencies, migrates, collects static files, rebuilds the web app and restarts the four `pms-*` services. Your `.env` files, uploads (`backend/media`) and database are kept.

If the server has a git clone instead (`git clone ... /opt/pms`), `deploy.sh` runs `git pull` first, and the GitHub Actions "Run workflow" button (with *deploy* ticked) can deploy. It needs the `PRODUCTION_HOST`, `PRODUCTION_USER` and `PRODUCTION_SSH_KEY` secrets.

### The December 2026 update (money, notifications, Swahili, payroll)

Before: run `bash /opt/pms/scripts/backup-automated.sh`, and do the update when the desk is quiet. The
first start after it adds about 30 migrations; they change columns of the folio, payment and invoice
tables, so the old version cannot simply be put back afterwards: going back means restoring the backup.

Nothing new is required in `.env`. Optional settings, with their defaults:

| Setting | Default | What for |
|---|---|---|
| `THROTTLE_USER_RATE` | `5000/hour` | Requests one person may make. It was 500, which a busy reception or bar used up within the hour |
| `PUSH_NOTIFICATIONS_ENABLED` | `True` | Notifications on staff phones; the worker needs outgoing HTTPS to `exp.host` |
| `EXPO_ACCESS_TOKEN`, `CHANNEL_PROVIDER` | empty | See `backend/.env.production.template` |

Emails to guests are sent by `pms-celery-worker` and `pms-celery-beat` with the `EMAIL_*` settings. With
no mail account nothing is sent, and the screens say so. Beat takes over its new jobs at the restart.

Afterwards, check for **every hotel** (Property page): the update does not change hotels that exist.

1. **Time zone.** Hotels made before this version may still say `America/New_York`, the old default. The
   business date, the night audit and all reports follow it: set `Africa/Dar_es_Salaam` before the first
   check-in, and outside the hours in which the two dates differ (07:00 to 24:00 in Tanzania is fine).
2. **Currency**, also an old default (`USD`). Amounts are not converted when it is changed.
3. **TIN and VRN**, printed on invoices. Numbers start at `INV-<hotel code>-000001`; old invoices keep theirs.
4. **Payroll** is off until the system admin switches it on (Modules page).
5. Folios nobody has touched since may show a total that still counts failed or refunded payments of the
   old version; it is put right by the next charge or payment.

### Updating the nginx site and systemd units

`setup-server.sh` only installs `deploy/nginx/pms.conf` when `/etc/nginx/sites-available/pms`
doesn't exist yet, and certbot has since edited the live copy (it added the `listen 443 ssl`,
certificate lines and HTTP->HTTPS redirect blocks). So **don't copy the repo file over it**;
merge the changes by hand, keeping certbot's lines:

1. `cp /etc/nginx/sites-available/pms /root/pms.nginx.bak`
2. Open both files side by side (`diff -u /etc/nginx/sites-available/pms /opt/pms/deploy/nginx/pms.conf`)
   and copy into the live file every `location` block and `add_header` line that's new in the repo
   file (inside the matching `server_name` block - the one certbot gave `listen 443 ssl`).
3. `nginx -t && systemctl reload nginx` (if `nginx -t` fails, restore the backup).

The systemd units are also only installed by `setup-server.sh`. After they change:

```bash
for s in pms-backend pms-web pms-celery-worker pms-celery-beat; do
    install -m 644 /opt/pms/deploy/systemd/$s.service /etc/systemd/system/$s.service
done
systemctl daemon-reload && systemctl restart pms-backend pms-web pms-celery-worker pms-celery-beat
```

### Guest ID documents are not public

Guest ID documents (`media/guest_documents/`), registration cards (`media/registration_cards/`) and
signatures (`media/signatures/`) are served only through the API
(`/api/v1/guests/files/<name>`, staff login required, own property only). Django checks access and
hands the file to nginx with `X-Accel-Redirect` to the `internal` location `/protected-media/`,
while direct `/media/guest_documents/...` (etc.) requests get 404. Both pieces are in
`deploy/nginx/pms.conf`; until the live nginx file has them, downloads through the API return 404
in production. Check after deploying:

```bash
curl -sI https://pmsapi.easyfixsoft.com/media/guest_documents/x.pdf | head -1   # 404
curl -sI https://pmsapi.easyfixsoft.com/protected-media/x | head -1             # 404
```

### Files removed from the repository

Uploading with `tar` never deletes files on the server. These old one-off scripts and output files
were removed from the repo and must be deleted on the server once:

```bash
cd /opt/pms/backend && rm -f rbac_check.py lukman_demo_setup.py debug_assign.py dump_users.py \
    fix_db.py cleanup_crud.py seed_demo_data.py seed_floors.py url_check.py check_imports.py \
    diag*.txt test_results*.txt isolation_results.xml
```

## Backups

`deploy/cron/pms-backup` (installed to `/etc/cron.d/pms-backup`, runs as root):

| When | What |
|---|---|
| Daily 02:30 | `scripts/backup-automated.sh`: `pg_dump` of `pms_db` (gzip) and a tar.gz of `/opt/pms/backend/media` into `/var/backups/hotel_pms/{database,media}/<date>/`, `latest.*` symlinks, backups older than 30 days deleted |
| Sunday 04:15 | `scripts/backup-verify.sh`: restores the newest dump into a scratch database `pms_restore_check`, runs sanity queries, drops it; fails if the newest dump is older than 2 days |

- Database settings come from `backend/.env` (`DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT`).
- Backups hold guest personal data: directories are `700`, files `600`, root only.
- A dump is only kept (and linked as `latest`) if `pg_dump` succeeded and the dump is complete.
- Results: `/var/backups/hotel_pms/backup.log`, `/var/log/hotel_pms/backup-cron.log`, and syslog
  (`journalctl -t hotel_pms_backup`). Set `BACKUP_EMAIL` in the cron file to get mails (needs `mail`).
- Change retention with `BACKUP_RETENTION_DAYS` in the cron file.
- **These backups are on the same disk as the database.** Copy `/var/backups/hotel_pms` off the
  server regularly (e.g. `rsync`/`rclone` to another machine or object storage) - a lost disk
  otherwise loses the backups too.

Check that backups are running: `ls -l /var/backups/hotel_pms/database/latest.sql.gz` (should be
from last night) and `tail /var/backups/hotel_pms/backup.log`.

Restore (asks for confirmation, overwrites the live database and media):

```bash
bash /opt/pms/scripts/restore.sh list          # available dates
systemctl stop pms-backend pms-celery-worker pms-celery-beat
bash /opt/pms/scripts/restore.sh 2026-11-02    # or: latest
systemctl start pms-backend pms-celery-worker pms-celery-beat
```

## Day-to-day

```bash
cd /opt/pms
make status        # are the services running?
make logs          # follow all PMS logs
make restart       # restart PMS only (other projects unaffected)
make backup        # manual backup
bash scripts/backup-verify.sh        # prove the newest backup restores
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
rm -f /etc/cron.d/pms-backup
rm -rf /opt/pms /var/log/hotel_pms && userdel pms
# Backups are kept in /var/backups/hotel_pms; delete them only when you are sure.
```
