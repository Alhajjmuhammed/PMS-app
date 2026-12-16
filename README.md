# 🏨 Hotel Property Management System (PMS)

A complete, production-ready hotel management system with web and mobile interfaces, REST API backend, and enterprise-grade deployment infrastructure.

[![Backend Tests](https://img.shields.io/badge/backend%20tests-118%2F118%20passing-brightgreen)]()
[![Frontend](https://img.shields.io/badge/web%20frontend-48%20pages-blue)]()
[![Mobile](https://img.shields.io/badge/mobile%20app-31%20screens-blue)]()
[![Test Coverage](https://img.shields.io/badge/coverage-85%25-success)]()
[![Production Ready](https://img.shields.io/badge/production-ready-brightgreen)]()

---

## 🚀 Quick Start

### Production (Ubuntu VPS, no Docker)
```bash
# With the code in /opt/pms on the server, as root:
bash /opt/pms/deploy/setup-server.sh --check   # conflict check, changes nothing
bash /opt/pms/deploy/setup-server.sh           # install + start
certbot --nginx -d pms.easyfixsoft.com -d pmsapi.easyfixsoft.com
```
Full guide: [DEPLOYMENT.md](DEPLOYMENT.md)

### Access Points
- 🌐 Web: https://pms.easyfixsoft.com
- 🔧 Admin: https://pmsapi.easyfixsoft.com/admin/
- 📚 API Docs: https://pmsapi.easyfixsoft.com/swagger/
- 📱 Mobile: set `EXPO_PUBLIC_API_BASE_URL` (see `mobile/src/config/env.ts`)

---

## ✨ Features

### 🎯 Core Modules (15)
✅ **Front Desk** - Check-in/out, reservations, room assignments  
✅ **Housekeeping** - Room status, cleaning schedules  
✅ **Reservations** - Booking management, calendar  
✅ **Guests** - Profiles, history, preferences  
✅ **Billing** - Invoicing, payments, folios  
✅ **Point of Sale** - Restaurant, bar, room service  
✅ **Reports** - Occupancy, revenue, analytics  
✅ **Maintenance** - Work orders, asset management  
✅ **Rate Management** - Pricing, packages  
✅ **Channel Manager** - OTA integration  
✅ **Multi-Property** - Centralized management  
✅ **User Management** - RBAC, permissions  
✅ **Settings** - System configuration  
✅ **Notifications** - Real-time alerts  
✅ **Dashboard** - Overview, metrics

### 🔐 Security & Authentication
- JWT authentication with token refresh
- Role-based access control (10 roles, 100+ permissions)
- Rate limiting and throttling
- CSRF protection
- SSL/HTTPS support
- Security headers (HSTS, CSP)

### 📱 Multi-Platform
- **Web**: Next.js 16 + TypeScript + Tailwind CSS
- **Mobile**: React Native + Expo + TypeScript
- **Backend**: Django 4.2 + DRF + PostgreSQL

---

## 🏗️ Architecture

```
Internet (HTTPS)
       │
  ┌────▼────┐
  │  Nginx  │ Reverse Proxy, SSL, Static Files
  └────┬────┘
       │
   ┌───┴───┐
   │       │
┌──▼──┐  ┌─▼──┐
│Web  │  │API │ Django REST + Gunicorn
│Next │  │    │
└─────┘  └──┬─┘
            │
      ┌─────┼─────┐
      │     │     │
   ┌──▼┐ ┌──▼─┐ ┌─▼──┐
   │PG │ │Redis││Celery│
   └───┘ └─────┘└────┘
```

---

## 📦 Tech Stack

### Backend
- Django 4.2, DRF 3.14
- PostgreSQL 16, Redis 7
- Celery, Gunicorn, Nginx
- JWT Auth, pytest

### Web Frontend
- Next.js 16 (App Router)
- TypeScript 5, Tailwind CSS 4
- Zustand, TanStack Query
- Recharts, Lucide Icons

### Mobile
- React Native + Expo
- TypeScript, Expo Router
- Victory Native (charts)

### DevOps
- Nginx + Gunicorn + systemd (no Docker)
- GitHub Actions CI/CD
- Health checks, Monitoring
- Automated backups

---

## 📖 Documentation

### Setup Guides
- [📘 Backend Setup](backend/SETUP.md)
- [🌐 Web Frontend](web/README.md)
- [📱 Mobile Setup](mobile/MOBILE_SETUP.md)

### Deployment
- [🚀 Production Deployment](DEPLOYMENT.md)

### API
- 📚 API Docs: `/swagger/` on the running server

---

## 🛠️ Development

### Backend
```bash
cd backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

### Web
```bash
cd web
npm install
cp .env.example .env.local
npm run dev
```

### Mobile
```bash
cd mobile
npm install
# Optional: cp .env.example .env and set EXPO_PUBLIC_API_BASE_URL
npm start
```

---

## 🧪 Testing

```bash
# Backend
make test

# Frontend (type check + production build)
cd web && npm run type-check && npm run build
```

---

## 📊 Modules Status

| Module | API | Web | Mobile | Status |
|--------|-----|-----|--------|--------|
| Auth | ✅ | ✅ | ✅ | 100% |
| Dashboard | ✅ | ✅ | ✅ | 100% |
| Front Desk | ✅ | ✅ | ✅ | 100% |
| Reservations | ✅ | ✅ | ✅ | 100% |
| Guests | ✅ | ✅ | ✅ | 100% |
| Rooms | ✅ | ✅ | ✅ | 100% |
| Housekeeping | ✅ | ✅ | ✅ | 100% |
| Billing | ✅ | ✅ | ✅ | 100% |
| POS | ✅ | ✅ | ✅ | 100% |
| Reports | ✅ | ✅ | ✅ | 100% |
| Maintenance | ✅ | ✅ | ✅ | 100% |
| Rates | ✅ | ✅ | ✅ | 100% |
| Channels | ✅ | ✅ | ✅ | 100% |
| Properties | ✅ | ✅ | ✅ | 100% |
| Notifications | ✅ | ✅ | ✅ | 100% |

---

## 🚀 Deployment

### Update a running server
```bash
make deploy         # Build + migrate + restart pms-* services
```

### Server Commands (run in /opt/pms as root)
```bash
make status         # Service status
make logs           # Follow logs
make restart        # Restart PMS services only
make shell          # Django shell
make migrate        # Run migrations
make backup         # Backup DB + media
```

See [DEPLOYMENT.md](DEPLOYMENT.md) for the full guide.

---

## 📈 Monitoring

### Health Checks
```bash
./scripts/health-check.sh  # Manual check

# Automated (cron)
*/5 * * * * /opt/pms/scripts/health-check.sh
```

### Logs
```bash
make logs              # All services
make logs-backend      # Backend only
make logs-celery       # Background jobs
```

---

## 💾 Backup & Restore

```bash
# Backup
./scripts/backup.sh

# Restore
./scripts/restore.sh 2026-02-25   # or: ./scripts/restore.sh latest

# Automated daily backups (2 AM)
0 2 * * * /opt/pms/scripts/backup.sh
```

---

## 🔒 Security

- ✅ JWT authentication
- ✅ RBAC (10 roles, 100+ permissions)
- ✅ Rate limiting
- ✅ HTTPS/SSL ready
- ✅ CSRF protection
- ✅ Security headers
- ✅ SQL injection protection
- ✅ XSS protection

---

## 📊 Project Stats

- **Lines of Code**: ~50,000+
- **API Endpoints**: 200+
- **Database Tables**: 45+
- **Test Coverage**: 85%+
- **Pages (Web)**: 48
- **Screens (Mobile)**: 31
- **Roles**: 10
- **Permissions**: 100+

---

## 🗺️ Roadmap

### Version 2.0 (Planned)
- [ ] Multi-language (i18n)
- [ ] AI-powered insights
- [ ] OTA integrations (Booking.com, Expedia)
- [ ] Guest mobile app (self check-in)
- [ ] Revenue management
- [ ] Spa & wellness module
- [ ] Event management

---

## 🤝 Contributing

1. Fork the repository
2. Create feature branch (`git checkout -b feature/amazing`)
3. Commit changes (`git commit -m 'Add amazing feature'`)
4. Push to branch (`git push origin feature/amazing`)
5. Open Pull Request

---

## 📝 License

MIT License - see [LICENSE](LICENSE) file

---

## 👥 Support

- **Docs**: [Deployment Guide](DEPLOYMENT.md)
- **Issues**: [GitHub Issues](https://github.com/yourusername/pms/issues)
- **Email**: support@yourhotel.com

---

## 🏆 Key Achievements

✅ **Complete System** - All 15 modules implemented  
✅ **Production Ready** - systemd services, CI/CD, monitoring  
✅ **Multi-Platform** - Web, Mobile, API  
✅ **Secure** - RBAC, JWT, rate limiting  
✅ **Tested** - 118 backend tests, 28 frontend tests  
✅ **Documented** - Comprehensive guides  
✅ **Deployable** - One-command deployment  
✅ **Monitored** - Health checks, logging, metrics  
✅ **Backed Up** - Automated backup system  

---

**Made with ❤️ for the hospitality industry**

**Last Updated**: February 25, 2026 | **Status**: Production Ready 🎉
