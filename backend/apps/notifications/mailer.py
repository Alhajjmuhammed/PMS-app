"""
The outgoing mail queue. An EmailLog row is the job and the log at once:

    PENDING -> SENDING -> SENT | FAILED | PENDING again (a later try)
            -> NO_ADDRESS | NOT_SET_UP | REPLACED (never sent)

``deliver`` takes a row with one UPDATE, so two workers (or a repeated task) never send
the same email twice. A row left in SENDING (the worker died while talking to the mail
server) is not sent again by itself: nobody knows whether the guest has it.
"""
import logging
import re
import smtplib
from datetime import timedelta
from email.utils import formataddr, parseaddr

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives, get_connection
from django.core.validators import validate_email
from django.db.models import F, Q
from django.utils import timezone

from apps.core.background import run_later

from .models import EmailLog

logger = logging.getLogger(__name__)

DELIVER_TASK = 'apps.notifications.tasks.deliver_email'
# Minutes to wait before try 2, 3, 4 and 5.
RETRY_MINUTES = (5, 15, 60, 240)
SMTP_TIMEOUT = 20
STUCK_AFTER = timedelta(minutes=30)
# Examples from the settings files that somebody forgot to replace.
EXAMPLE_FROM = ('noreply@hotelpms.com', 'noreply@yourhotel.com')
EXAMPLE_USER = 'your-email@gmail.com'

NOT_SET_UP_TEXT = 'Email is not set up on this server, so nothing was sent.'


def one_line(text, limit=200):
    """Text for a mail header: no line breaks or control characters."""
    return ' '.join(re.sub(r'[\x00-\x1f\x7f  ]', ' ', str(text or '')).split())[:limit]


def valid_address(address):
    """The address if it is one, else ''."""
    address = (address or '').strip()
    try:
        validate_email(address)
    except ValidationError:
        return ''
    return address


def email_ready():
    """Can this server send email at all? (Not: will the mail server accept it.)"""
    if not getattr(settings, 'EMAIL_ENABLED', True):
        return False
    backend = settings.EMAIL_BACKEND
    if backend.endswith(('console.EmailBackend', 'dummy.EmailBackend')):
        return False
    if backend.endswith('smtp.EmailBackend'):
        if not settings.EMAIL_HOST or not sender_address():
            return False
        if settings.EMAIL_HOST_USER:
            return bool(settings.EMAIL_HOST_PASSWORD) and settings.EMAIL_HOST_USER != EXAMPLE_USER
        # No sign-in: fine for the server's own mail relay, never for the default Gmail.
        return settings.EMAIL_HOST != 'smtp.gmail.com'
    return True


def sender_address():
    address = parseaddr(settings.DEFAULT_FROM_EMAIL or '')[1]
    if address in EXAMPLE_FROM:
        address = valid_address(settings.EMAIL_HOST_USER)
    return address


def sender(name=''):
    """From header: the server's address under the hotel's name."""
    return formataddr((one_line(name, 80), sender_address() or 'noreply@localhost'))


def enqueue(log):
    """Send a PENDING row in the background. If that cannot start now, the sweep does it."""
    run_later(DELIVER_TASK, log.pk)


def _finish(log, status, message='', **fields):
    EmailLog.objects.filter(pk=log.pk).update(status=status, error_message=message, next_try_at=None, **fields)


def _friendly_error(exc):
    """(text for the staff, may a later try help?). The details go to the server log."""
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        codes = [code for code, _text in exc.recipients.values()]
        if codes and all(code >= 500 for code in codes):
            return 'The mail server refused this address. Please check it.', False
        return 'The mail server did not accept this address for now.', True
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return 'The mail server refused the sign-in of this system. Ask your system administrator.', True
    if isinstance(exc, smtplib.SMTPSenderRefused):
        return 'The mail server refused the sender address of this system. Ask your system administrator.', True
    if isinstance(exc, smtplib.SMTPResponseException) and exc.smtp_code >= 500:
        return 'The mail server refused the email.', False
    return 'The mail server could not be reached.', True


def deliver(log_id):
    """Send one waiting row. Returns its new status, or None when it was not ours to send."""
    now = timezone.now()
    claimed = EmailLog.objects.filter(pk=log_id, status=EmailLog.Status.PENDING).update(
        status=EmailLog.Status.SENDING, claimed_at=now, attempts=F('attempts') + 1)
    if not claimed:
        return None
    log = EmailLog.objects.select_related('property').get(pk=log_id)
    try:
        message = _build(log)
    except Exception:
        logger.exception('Email %s could not be put together', log_id)
        _finish(log, EmailLog.Status.FAILED, 'The email could not be put together.')
        return EmailLog.Status.FAILED
    if message is None:   # _build has said why
        return EmailLog.objects.values_list('status', flat=True).get(pk=log_id)
    try:
        message.connection = get_connection(timeout=SMTP_TIMEOUT)
        message.send(fail_silently=False)
    except Exception as exc:
        text, temporary = _friendly_error(exc)
        logger.error('Email %s was not sent: %s: %s', log_id, type(exc).__name__, exc)
        if temporary and log.attempts <= len(RETRY_MINUTES):
            EmailLog.objects.filter(pk=log_id).update(
                status=EmailLog.Status.PENDING, error_message=f'{text} It will be tried again.',
                next_try_at=timezone.now() + timedelta(minutes=RETRY_MINUTES[log.attempts - 1]))
            return EmailLog.Status.PENDING
        _finish(log, EmailLog.Status.FAILED, text)
        return EmailLog.Status.FAILED
    _finish(log, EmailLog.Status.SENT, sent_at=timezone.now())
    return EmailLog.Status.SENT


def _build(log):
    """The email of a row, or None after writing down why there is nothing to send."""
    if not email_ready():
        _finish(log, EmailLog.Status.NOT_CONFIGURED, NOT_SET_UP_TEXT)
        return None
    if log.kind:
        from .guest_email import build
        return build(log)
    return message_for(log, log.subject, log.body)


def message_for(log, subject, text, html=None, hotel=None):
    """
    The EmailMultiAlternatives of a row. Subject and names are stripped of line breaks,
    so nothing a guest typed can add a header; answers go to the hotel's own address.
    """
    hotel = hotel or log.property
    reply_to = valid_address(hotel.email) if hotel else ''
    address = sender_address() or 'noreply@localhost'
    email = EmailMultiAlternatives(
        subject=one_line(subject), body=text, from_email=sender(hotel.name if hotel else ''),
        to=[log.to_email], cc=[log.cc_email] if log.cc_email else None,
        reply_to=[reply_to] if reply_to else None,
        headers={
            'Auto-Submitted': 'auto-generated',
            # the same on every try: mail programs then show it once
            'Message-ID': f'<pms-email-{log.pk}@{address.rsplit("@", 1)[-1]}>',
        })
    if html:
        email.attach_alternative(html, 'text/html')
    return email


def deliver_waiting(limit=200):
    """The sweep: later tries, and rows whose background task never ran."""
    now = timezone.now()
    EmailLog.objects.filter(status=EmailLog.Status.SENDING, claimed_at__lt=now - STUCK_AFTER).update(
        status=EmailLog.Status.FAILED,
        error_message='Sending was interrupted, so it is not known whether this arrived. '
                      'Use "Send again" if the guest did not get it.')
    waiting = EmailLog.objects.filter(status=EmailLog.Status.PENDING).filter(
        Q(next_try_at__isnull=True) | Q(next_try_at__lte=now)).order_by('pk').values_list('pk', flat=True)
    sent = 0
    for pk in list(waiting[:limit]):
        sent += deliver(pk) == EmailLog.Status.SENT
    return sent
