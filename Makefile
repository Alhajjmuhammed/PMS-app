# PMS - Makefile for common commands (no Docker)
# Server targets assume the app lives in /opt/pms and are run as root.

APP_DIR ?= /opt/pms
SERVICES = pms-backend pms-web pms-celery-worker pms-celery-beat
MANAGE = cd $(APP_DIR)/backend && sudo -u pms env DJANGO_SETTINGS_MODULE=config.settings.production venv/bin/python manage.py

.PHONY: help setup deploy restart status logs logs-backend logs-web logs-celery shell migrate createsuperuser check backup backup-verify health dev-backend dev-web test

help:
	@echo "PMS - Available Commands:"
	@echo ""
	@echo "Server (run as root on the VPS):"
	@echo "  make setup          - One-time server setup (deploy/setup-server.sh)"
	@echo "  make deploy         - Pull, build and restart (scripts/deploy.sh)"
	@echo "  make restart        - Restart all pms-* services"
	@echo "  make status         - Show service status"
	@echo "  make logs           - Follow logs of all pms-* services"
	@echo "  make logs-backend   - Follow backend logs"
	@echo "  make logs-web       - Follow web logs"
	@echo "  make logs-celery    - Follow Celery worker + beat logs"
	@echo "  make shell          - Open Django shell"
	@echo "  make migrate        - Run database migrations"
	@echo "  make createsuperuser- Create Django superuser"
	@echo "  make check          - Run Django deploy checks"
	@echo "  make backup         - Backup database and media"
	@echo "  make backup-verify  - Restore newest backup into a scratch DB to prove it works"
	@echo "  make health         - Run health check"
	@echo ""
	@echo "Local development:"
	@echo "  make dev-backend    - Run Django dev server"
	@echo "  make dev-web        - Run Next.js dev server"
	@echo "  make test           - Run backend tests"
	@echo ""

setup:
	bash deploy/setup-server.sh

deploy:
	bash scripts/deploy.sh

restart:
	systemctl restart $(SERVICES)

status:
	systemctl --no-pager status $(SERVICES)

logs:
	journalctl -f $(addprefix -u ,$(SERVICES))

logs-backend:
	journalctl -f -u pms-backend

logs-web:
	journalctl -f -u pms-web

logs-celery:
	journalctl -f -u pms-celery-worker -u pms-celery-beat

shell:
	$(MANAGE) shell

migrate:
	$(MANAGE) migrate --noinput

createsuperuser:
	$(MANAGE) createsuperuser

check:
	$(MANAGE) check --deploy

backup:
	bash scripts/backup.sh

backup-verify:
	bash scripts/backup-verify.sh

health:
	bash scripts/health-check.sh

dev-backend:
	cd backend && python manage.py runserver

dev-web:
	cd web && npm run dev

test:
	cd backend && python -m pytest
