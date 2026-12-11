# Settings package
import os
from pathlib import Path

# Load backend/.env BEFORE reading DJANGO_ENV, so `python manage.py ...` in a
# bare shell on the server honours DJANGO_ENV=production from .env instead of
# silently running development settings (DEBUG=True, SQLite).
# override=False: variables already set in the real environment always win.
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent.parent.parent / '.env', override=False)
except ImportError:  # pragma: no cover - python-dotenv is in requirements
    pass

# Only pick a settings module here when Django was pointed at this package
# itself (DJANGO_SETTINGS_MODULE=config.settings, the manage.py/wsgi default).
# If an explicit submodule such as config.settings.production or
# config.settings.testing is requested, Django imports that module directly
# and we must not also import another settings module as a side effect.
_requested_module = os.environ.get('DJANGO_SETTINGS_MODULE', '')

if _requested_module in ('', 'config.settings'):
    # Determine which settings to use based on environment
    environment = os.environ.get('DJANGO_ENV', 'development')

    if environment == 'production':
        from .production import *
    elif environment == 'development':
        from .development import *
    else:
        # Default to development
        from .development import *
