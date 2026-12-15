"""
SMS. Email is in mailer.py / guest_email.py, phone notifications in push.py / events.py.
"""

import logging
from django.conf import settings

logger = logging.getLogger(__name__)


class SMSService:
    """Service for sending SMS via Twilio"""
    
    def __init__(self):
        self.enabled = getattr(settings, 'SMS_ENABLED', False)
        self.account_sid = getattr(settings, 'TWILIO_ACCOUNT_SID', None)
        self.auth_token = getattr(settings, 'TWILIO_AUTH_TOKEN', None)
        self.from_number = getattr(settings, 'TWILIO_FROM_NUMBER', None)
    
    def send_sms(self, to_number: str, message: str) -> bool:
        """
        Send SMS message
        
        Args:
            to_number: Recipient phone number (E.164 format)
            message: SMS message text
        """
        if not self.enabled:
            logger.warning("SMS is disabled")
            return False
        
        if not all([self.account_sid, self.auth_token, self.from_number]):
            logger.error("Twilio credentials not configured")
            return False
        
        try:
            from twilio.rest import Client
            
            client = Client(self.account_sid, self.auth_token)
            
            message = client.messages.create(
                body=message,
                from_=self.from_number,
                to=to_number
            )
            
            logger.info(f"SMS sent to {to_number}: {message.sid}")
            return True
            
        except Exception as e:
            logger.error(f"Failed to send SMS: {str(e)}")
            return False
    
    def send_reservation_confirmation_sms(self, reservation) -> bool:
        """Send reservation confirmation via SMS"""
        if not reservation.guest.phone:
            return False
        
        message = f"""
{reservation.hotel.name} - Reservation Confirmed!
Code: {reservation.confirmation_number}
Check-in: {reservation.check_in_date}
        """.strip()
        
        return self.send_sms(reservation.guest.phone, message)


sms_service = SMSService()


def send_sms(to_number: str, message: str):
    """Send SMS"""
    return sms_service.send_sms(to_number, message)
