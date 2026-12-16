"""
Swahili words of the copy of a restaurant order (order_pdf.py), the same as on the web print page:
tests/test_poslink_order_copy.py compares them with web/src/lib/sw.json.
"""
MONTHS = ('Jan', 'Feb', 'Mac', 'Apr', 'Mei', 'Jun', 'Jul', 'Ago', 'Sep', 'Okt', 'Nov', 'Des')
TEXTS = {
    'COPY': 'NAKALA',
    'Copy of a restaurant bill charged to room {number}': 'Nakala ya bili ya mgahawa iliyowekwa chumba {number}',
    'This is not a fiscal receipt.': 'Hii si risiti ya EFD.',
    'This is not a ZRA (VFMS) fiscal receipt.': 'Hii si risiti ya ZRA (VFMS).',
    'This document is not a fiscal receipt.': 'Hati hii si risiti ya kodi.',
    'Printed by the hotel reception on {date}.': 'Imechapishwa na mapokezi ya hoteli {date}.',
    'Restaurant': 'Mgahawa',
    'Order': 'Oda',
    'Ordered': 'Iliagizwa',
    'Table': 'Meza',
    'Delivery': 'Kupelekewa',
    'Pick up': 'Kuchukua',
    'Charged to the room': 'Iliwekwa kwenye chumba',
    'Room and guest': 'Chumba na mgeni',
    'Room {number}': 'Chumba {number}',
    'Bill': 'Bili',
    'Cashier': 'Mtunza fedha',
    'The whole order was charged to this room.': 'Oda yote imewekwa kwenye chumba hiki.',
    'The bill was split by items. Only the items of this room are shown.':
        'Bili iligawanywa kwa bidhaa. Zinaonyeshwa bidhaa za chumba hiki tu.',
    'The bill was shared equally: this room has share {person} of {people}. The items are those of the whole order.':
        'Bili iligawanywa sawasawa: chumba hiki kina sehemu ya {person} kati ya {people}. Bidhaa ni za oda yote.',
    'What was left to pay of this order was shared equally: this room has share {person} of {people}. The items are those of the whole order.':
        'Kiasi kilichobaki kulipwa cha oda hii kiligawanywa sawasawa: chumba hiki kina sehemu ya {person} kati ya {people}. Bidhaa ni za oda yote.',
    'Only a part of this order was charged to this room. The items are those of the whole order.':
        'Sehemu tu ya oda hii imewekwa kwenye chumba hiki. Bidhaa ni za oda yote.',
    'This charge was taken back on {date}. The guest does not pay it.': 'Gharama hii iliondolewa {date}. Mgeni hailipi.',
    'Only the items that came with the charge are known.': 'Zinajulikana bidhaa zilizokuja na gharama hii tu.',
    'Item ordered': 'Bidhaa',
    'Amount': 'Kiasi',
    '{count} more items are not shown.': 'Bidhaa nyingine {count} hazionyeshwi.',
    'Subtotal': 'Jumla ndogo',
    'Discount': 'Punguzo',
    'Service charge': 'Gawio la huduma',
    'Delivery fee': 'Ada ya kupeleka',
    'Tax': 'Kodi',
    'Order total': 'Jumla ya oda',
    'Tax, fees, discounts and earlier payments': 'Kodi, ada, punguzo na malipo ya awali',
    'Charged to room {number}': 'Imewekwa chumba {number}',
    'Tax in this amount': 'Kodi ndani ya kiasi hiki',
    'Rate used for this charge': 'Kiwango kilichotumika kwa gharama hii',
    'On the hotel bill': 'Kwenye bili ya hoteli',
    'The whole order': 'Oda yote',
    'The restaurant sent this order on {date}, after the charge. It is the order as it was then.':
        'Mgahawa ulituma oda hii {date}, baada ya gharama kuwekwa. Hivi ndivyo oda ilivyokuwa wakati huo.',
    'The restaurant has changed it since the charge.': 'Mgahawa umeibadilisha tangu gharama ilipowekwa.',
    'The restaurant system does not have this order any more, or is an older version.':
        'Mfumo wa mgahawa hauna tena oda hii, au ni toleo la zamani.',
    'The restaurant system sent an answer that cannot be read.': 'Mfumo wa mgahawa umetuma jibu lisilosomeka.',
    'The restaurant uses another currency now, so its order cannot be shown with this charge.':
        'Mgahawa unatumia sarafu nyingine sasa, kwa hiyo oda yake haiwezi kuonyeshwa na gharama hii.',
    'The connection with this restaurant has ended.': 'Muunganisho na mgahawa huu umekwisha.',
    'The restaurant system does not accept our key. Make a new code and connect again.':
        'Mfumo wa mgahawa haukubali ufunguo wetu. Tengeneza msimbo mpya na uunganishe tena.',
    'The restaurant system did not answer in time.': 'Mfumo wa mgahawa haukujibu kwa wakati.',
    'The restaurant system cannot be reached.': 'Mfumo wa mgahawa haupatikani.',
}
