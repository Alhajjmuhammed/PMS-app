"""
Celery Beat Schedule Configuration
Defines periodic tasks for Hotel PMS
"""

from celery.schedules import crontab

# Celery Beat Schedule
CELERY_BEAT_SCHEDULE = {
    # Clean up expired tokens daily at 2 AM
    'cleanup-expired-tokens': {
        'task': 'apps.core.tasks.cleanup_expired_tokens',
        'schedule': crontab(hour=2, minute=0),
        'options': {
            'expires': 3600,  # Task expires after 1 hour
        }
    },
    
    # Clean up old activity logs weekly on Sunday at 3 AM
    'cleanup-old-activity-logs': {
        'task': 'apps.core.tasks.cleanup_old_activity_logs',
        'schedule': crontab(hour=3, minute=0, day_of_week=0),
        'kwargs': {'days': 90},  # Keep 90 days of logs
        'options': {
            'expires': 7200,
        }
    },
    
    # Generate night audit daily at 11:30 PM. Each property is audited on its
    # own business date; the task also catches up on dates missed since the
    # last completed audit (up to 7), so a late or missed run is not lost.
    'generate-night-audit': {
        'task': 'apps.core.tasks.generate_night_audit_task',
        'schedule': crontab(hour=23, minute=30),
        'options': {
            # A run delayed past local midnight closes the previous business
            # date (see apps.core.business_date), so a longer expiry is safe.
            'expires': 6 * 3600,
        }
    },

    # Morning catch-up: if last night's audit did not run, close that date
    # before guests check out. A no-op when it already ran (idempotent).
    'night-audit-catch-up': {
        'task': 'apps.core.tasks.generate_night_audit_task',
        'schedule': crontab(hour=5, minute=0),
        'options': {
            'expires': 3 * 3600,
        }
    },
    
    # Send reservation reminders daily at 9 AM
    'send-reservation-reminders': {
        'task': 'apps.core.tasks.send_reservation_reminder_task',
        'schedule': crontab(hour=9, minute=0),
        'options': {
            'expires': 3600,
        }
    },
    
    # Disabled: generate_daily_reports_task just re-runs the night audit, and at
    # 1 AM date.today() is already the NEW day, so it marked that day's arrivals
    # as no-shows and posted tonight's charges early. The 23:30 night audit
    # above already produces the daily statistics.
    # 'generate-daily-reports': {
    #     'task': 'apps.core.tasks.generate_daily_reports_task',
    #     'schedule': crontab(hour=1, minute=0),
    #     'options': {
    #         'expires': 3600,
    #     }
    # },
    
    # Health check every 5 minutes (monitor system health)
    # 'system-health-check': {
    #     'task': 'apps.core.tasks.system_health_check',
    #     'schedule': 300.0,  # 5 minutes in seconds
    # },
}
