"""
Every word of the emails guests receive, by language (Guest.language). This is the only
place for it: a new language is a new entry with the same keys (a missing key falls back
to English). The layout is in templates/notifications/guest_email.html / .txt.

{hotel}, {guest}, {number} ... are filled in by guest_email.py; they are plain text and
are escaped in the HTML version.
"""

TEXTS = {
    'en': {
        'BOOKING_CONFIRMED': {
            'subject': 'Booking confirmed: {hotel}, {check_in} ({number})',
            'title': 'Your booking is confirmed',
            'intro': 'Thank you for choosing {hotel}. Your booking is confirmed.',
        },
        'BOOKING_CHANGED': {
            'subject': 'Booking changed: {hotel}, {check_in} ({number})',
            'title': 'Your booking was changed',
            'intro': 'Your booking at {hotel} was changed. These are the new details.',
        },
        'BOOKING_CANCELLED': {
            'subject': 'Booking cancelled: {hotel} ({number})',
            'title': 'Your booking was cancelled',
            'intro': 'Your booking at {hotel} was cancelled. If you did not expect this, please contact us.',
        },
        'ARRIVAL_REMINDER': {
            'subject': 'See you tomorrow at {hotel} ({number})',
            'title': 'We look forward to seeing you',
            'intro': 'This is a reminder of your stay at {hotel}, starting on {check_in}.',
        },
        'greeting': 'Dear {guest},',
        'greeting_no_name': 'Dear guest,',
        'number': 'Confirmation number',
        'arrival': 'Arrival',
        'departure': 'Departure',
        'nights': 'Nights',
        'rooms': 'Room',
        'guests': 'Guests',
        'room_price': 'Room price',
        'taxes': 'Taxes',
        'total': 'Total',
        'from_time': 'from {time}',
        'until_time': 'until {time}',
        'adults': '{n} adults',
        'adult': '1 adult',
        'children': '{n} children',
        'child': '1 child',
        'policies': 'Good to know',
        'not_refundable': 'This price is not refundable.',
        'contact': 'Questions or changes? Reply to this email or contact the hotel:',
        'contact_no_reply': 'Questions or changes? Please contact the hotel:',
        'phone': 'Phone',
        'email': 'Email',
        # names used in dates, so that they do not depend on the server's language
        'weekdays': ('Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'),
        'months': ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
                   'September', 'October', 'November', 'December'),
    },
    'sw': {
        'BOOKING_CONFIRMED': {
            'subject': 'Nafasi imethibitishwa: {hotel}, {check_in} ({number})',
            'title': 'Nafasi yako imethibitishwa',
            'intro': 'Asante kwa kuchagua {hotel}. Nafasi yako imethibitishwa.',
        },
        'BOOKING_CHANGED': {
            'subject': 'Nafasi imebadilishwa: {hotel}, {check_in} ({number})',
            'title': 'Nafasi yako imebadilishwa',
            'intro': 'Nafasi yako katika {hotel} imebadilishwa. Haya ndiyo maelezo mapya.',
        },
        'BOOKING_CANCELLED': {
            'subject': 'Nafasi imeghairiwa: {hotel} ({number})',
            'title': 'Nafasi yako imeghairiwa',
            'intro': 'Nafasi yako katika {hotel} imeghairiwa. Kama hukutarajia hili, tafadhali wasiliana nasi.',
        },
        'ARRIVAL_REMINDER': {
            'subject': 'Tunakusubiri kesho katika {hotel} ({number})',
            'title': 'Tunakusubiri kwa furaha',
            'intro': 'Huu ni ukumbusho wa kukaa kwako katika {hotel}, kuanzia {check_in}.',
        },
        'greeting': 'Habari {guest},',
        'greeting_no_name': 'Habari mgeni wetu,',
        'number': 'Namba ya uthibitisho',
        'arrival': 'Kuwasili',
        'departure': 'Kuondoka',
        'nights': 'Usiku',
        'rooms': 'Chumba',
        'guests': 'Wageni',
        'room_price': 'Bei ya chumba',
        'taxes': 'Kodi',
        'total': 'Jumla',
        'from_time': 'kuanzia saa {time}',
        'until_time': 'hadi saa {time}',
        'adults': 'watu wazima {n}',
        'adult': 'mtu mzima 1',
        'children': 'watoto {n}',
        'child': 'mtoto 1',
        'policies': 'Mambo ya kujua',
        'not_refundable': 'Bei hii hairudishwi.',
        'contact': 'Una swali au mabadiliko? Jibu barua pepe hii au wasiliana na hoteli:',
        'contact_no_reply': 'Una swali au mabadiliko? Tafadhali wasiliana na hoteli:',
        'phone': 'Simu',
        'email': 'Barua pepe',
        'weekdays': ('Jumatatu', 'Jumanne', 'Jumatano', 'Alhamisi', 'Ijumaa', 'Jumamosi', 'Jumapili'),
        'months': ('Januari', 'Februari', 'Machi', 'Aprili', 'Mei', 'Juni', 'Julai', 'Agosti',
                   'Septemba', 'Oktoba', 'Novemba', 'Desemba'),
    },
}


def texts_for(language):
    """The texts of a language ('sw', 'sw-TZ' ...); whatever is missing is in English."""
    code = (language or 'en').lower().replace('_', '-').split('-')[0]
    return {**TEXTS['en'], **TEXTS.get(code, {})}
