"""
Swahili texts of the guest's bill / invoice PDF. Same words as the web print page:
tests/test_language.py compares them with web/src/lib/sw.json. A text that is not
here (a hotel's own tax name, a line description) is printed as stored.
"""
TEXTS = {
    'Invoice': 'Ankara',
    'Cancelled invoice': 'Ankara iliyoghairiwa',
    'Guest bill': 'Bili ya mgeni',
    '{title} no.:': 'Namba ya {title}:',
    'Phone:': 'Simu:',
    'Email:': 'Barua pepe:',
    'Website:': 'Tovuti:',
    'TIN:': 'TIN:',
    'VRN:': 'VRN:',
    'Date:': 'Tarehe:',
    'Due date:': 'Mwisho wa kulipa:',
    'Folio:': 'Folio:',
    'Bill to': 'Kwa',
    'Guest:': 'Mgeni:',
    'Stay': 'Muda wa kukaa',
    'Room:': 'Chumba:',
    'Check-in:': 'Kuingia:',
    'Check-out:': 'Kutoka:',
    'Booking:': 'Namba ya nafasi:',
    'Date': 'Tarehe',
    'Description': 'Maelezo',
    'Qty': 'Idadi',
    'Unit price': 'Bei ya kimoja',
    'Amount': 'Kiasi',
    'No charges': 'Hakuna gharama',
    '{name} on {amount}': '{name} kwa {amount}',
    '{count} guest nights x {amount}': 'wageni kwa usiku {count} x {amount}',
    '{count} guest nights x {amount} ({rate})': 'wageni kwa usiku {count} x {amount} ({rate})',
    '{count} guest nights': 'wageni kwa usiku {count}',
    'Infrastructure tax': 'Kodi ya miundombinu',
    'Hotel levy': 'Tozo ya hoteli',
    'VAT': 'VAT',
    'Subtotal': 'Jumla ndogo',
    'Total tax': 'Jumla ya kodi',
    'Total': 'Jumla',
    'Paid': 'Imelipwa',
    'Balance due': 'Kiasi kinachodaiwa',
    'Tax': 'Kodi',
    'Other tax': 'Kodi nyingine',
    'Payments': 'Malipo',
    'Cash': 'Fedha taslimu',
    'Credit Card': 'Kadi ya mkopo',
    'Debit Card': 'Kadi ya benki',
    'Bank Transfer': 'Uhamisho wa benki',
    'City Ledger': 'Deni la kampuni',
    'Voucher': 'Vocha',
    'Loyalty Points': 'Pointi za uaminifu',
    'Pending': 'Inasubiri',
    'Failed': 'Haikufanikiwa',
    'Refunded': 'Imerudishwa',
    'Charges': 'Gharama',
    'Discount': 'Punguzo',
    'Total in {currency} ({rate})': 'Jumla kwa {currency} ({rate})',
    'The hotel owes the guest': 'Hoteli inadaiwa na mgeni',
    'In {currency}': 'Kwa {currency}',
    'Refund': 'Marejesho',
    'Given back {amount} ({rate})': 'Imerudishwa {amount} ({rate})',
    'Received {amount} ({rate})': 'Imepokelewa {amount} ({rate})',
    'Voided': 'Imefutwa',
    'Voided: {description}': 'Imefutwa: {description}',
    'M-Pesa': 'M-Pesa',
    'Mixx by Yas (Tigo Pesa)': 'Mixx by Yas (Tigo Pesa)',
    'Airtel Money': 'Airtel Money',
    'HaloPesa': 'HaloPesa',
    'TRA receipt no.:': 'Namba ya risiti ya TRA:',
    # (names by the hotel's place: apps/properties/places.py)
    'ZRA (VFMS) receipt no.:': 'Namba ya risiti ya ZRA (VFMS):',
    'Fiscal receipt no.:': 'Namba ya risiti ya kodi:',
    'ZRA no.:': 'Namba ya ZRA:',
    'Tax number:': 'Namba ya mlipakodi:',
    'VAT number:': 'Namba ya VAT:',
    'This is not a ZRA (VFMS) fiscal receipt.': 'Hii si risiti ya ZRA (VFMS).',
    'This document is not a fiscal receipt.': 'Hati hii si risiti ya kodi.',
    'Restaurant charges: ZRA (VFMS) receipt issued by the restaurant.':
        'Gharama za mgahawa: risiti ya ZRA (VFMS) inatolewa na mgahawa.',
    'Restaurant charges: ZRA (VFMS) receipt issued by the hotel.':
        'Gharama za mgahawa: risiti ya ZRA (VFMS) inatolewa na hoteli.',
    'The restaurant gives the fiscal receipt for its charges.': 'Mgahawa hutoa risiti ya kodi kwa gharama zake.',
    'The hotel gives the fiscal receipt for the restaurant charges.': 'Hoteli hutoa risiti ya kodi kwa gharama za mgahawa.',
    'Verification code:': 'Namba ya uthibitisho:',
    'Restaurant ({name}), order {number}': 'Mgahawa ({name}), oda {number}',
    'Restaurant, order {number}': 'Mgahawa, oda {number}',
    'Taken back: Restaurant ({name}), order {number}': 'Imeondolewa: Mgahawa ({name}), oda {number}',
    'Taken back: Restaurant, order {number}': 'Imeondolewa: Mgahawa, oda {number}',
    'Tax included, charged by the restaurant.': 'Kodi imejumuishwa, imetozwa na mgahawa.',
    'Restaurant charges: fiscal receipt issued by the restaurant.':
        'Gharama za mgahawa: risiti ya EFD inatolewa na mgahawa.',
    'Restaurant charges: fiscal receipt issued by the hotel.':
        'Gharama za mgahawa: risiti ya EFD inatolewa na hoteli.',
    'This is not a fiscal receipt.': 'Hii si risiti ya EFD.',
    'This invoice was made for {amount}. The bill has changed since; the amounts above are the current ones.':
        'Ankara hii ilitengenezwa kwa {amount}. Bili imebadilika tangu wakati huo; viwango vilivyo juu ni vya sasa.',
    'Page {page}': 'Ukurasa {page}',
    # the file of the restaurant charges (api/v1/poslink/views.StatementView)
    'Restaurant': 'Mgahawa',
    'Outlet': 'Sehemu ya mauzo',
    'Order': 'Oda',
    'Room': 'Chumba',
    'Guest': 'Mgeni',
    'Folio': 'Folio',
    'Cashier': 'Mtunza fedha',
    'Currency': 'Sarafu',
    'Amount on the bill': 'Kiasi kwenye bili',
    'Hotel currency': 'Sarafu ya hoteli',
    'Status': 'Hali',
    'Taken back': 'Imeondolewa',
    'Reason': 'Sababu',
    'Key': 'Ufunguo',
    'On the bill': 'Ipo kwenye bili',
    'Total on bills': 'Jumla kwenye bili',
}


def translator(lang, texts=TEXTS):
    """text, **values -> the text in this language ('sw'; anything else: English)."""
    def tr(text, **values):
        if lang == 'sw':
            text = texts.get(text, text)
        for name, value in values.items():
            text = text.replace('{%s}' % name, str(value))
        return text
    return tr
