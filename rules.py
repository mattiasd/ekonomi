"""Categorisation rules. Edit freely - first matching rule wins.

Matching order for every imported line:
  1. ACCOUNT_NUMBERS - counterparty bank account (own accounts, kids, partner)
  2. RULES           - regex on description / payee / message (case-insensitive)
  3. MCC             - Bank Norwegian merchant category (fallback for that card)
  4. otherwise Expenses:Ukategorisert, flagged '!' so it stands out in Fava
"""

from decimal import Decimal


def D(x):
    return Decimal(str(x))


# Money moving between our own accounts / cards goes through this clearing
# account. Both sides post to it, so it should hover around 0; a lingering
# balance means one side is missing (e.g. a payment in flight).
TRANSFER = "Assets:Overforinger"

# Sparebanken Møre accounts we import (number -> ledger account).
OWN = {
    "39051782678": "Assets:SBM:Lonnskonto",
    "39052755666": "Assets:SBM:Felleskonto",
    "39051779782": "Liabilities:SBM:Boligkreditt",
    "39051782643": "Assets:SBM:Boligkreditt-trekk",
    "39052391990": "Assets:SBM:Barnesparing",
    # Children's accounts: their own spending is booked as Expenses:Barn:<name>
    "39051891167": "Assets:Barn:Iver-91167",
    "39052030653": "Assets:Barn:Iver-30653",
    "39051891191": "Assets:Barn:Linus-91191",
    "39052030742": "Assets:Barn:Linus-30742",
    "39052289339": "Assets:Barn:Live-89339",
    "39053596502": "Assets:Barn:Live-96502",
}

ACCOUNT_NUMBERS = {
    **{no: TRANSFER for no in OWN},
    # Card bills
    "15063165058": TRANSFER,  # NorgesGruppen Finans (Trumf Visa)
    "15031563892": TRANSFER,  # Bank Norwegian
    # Marianne's own account - her contribution to the household
    "39051782651": "Income:Overforing:Marianne",
    "97500633399": "Assets:Nordnet:Pensjon",
    "40602853456": "Expenses:Hytte:Hytteforening",  # hytteforeningen (veg, brøyting) - ikke sameiet  # Nordnet pensjonsforsikring (sparing)
}

# Rules that depend on the amount (absolute value, kr): pattern, min, max, account.
# Checked before RULES. A target "split:<name>" is divided by SPLITS below.
AMOUNT_RULES = [
    # Tafjord Connect: two subscriptions; the small one is the cabin's internet
    (r"TAFJORD CONNECT", 450, 700, "Expenses:Hytte:Internett"),
    (r"TAFJORD CONNECT", 700, 2000, "Expenses:Bolig:Internett-TV"),
    # Gjensidige: three policies paid monthly by AvtaleGiro (see documents/forsikring)
    (r"GJENSIDIGE FORSIKRING", 150, 300, "split:gjensidige-tekna-innbo"),
    (r"GJENSIDIGE FORSIKRING", 800, 1100, "Expenses:Bil:Forsikring:VW-ID4"),
    (r"GJENSIDIGE FORSIKRING", 1100, 1600, "split:gjensidige-hus-volvo"),
]

# Proportional splits, weights = yearly premium from the renewal invoice.
SPLITS = {
    # 88553028 Tekna og KOL, 2027 prices: innbo Resvegen 48B 1 096, Trysethaugen 32 1 333
    "gjensidige-tekna-innbo": {"Expenses:Hytte:Forsikring": 1096,
                               "Expenses:Bolig:Forsikring": 1333},
    # 81872340 Privatforsikring 2026-27: hus 6 844 + grunnpris 298,
    # Volvo XC70 7 190 + trafikkforsikringsavgift 2 380
    "gjensidige-hus-volvo": {"Expenses:Bolig:Forsikring": 6844 + 298,
                             "Expenses:Bil:Forsikring:Volvo-XC70": 7190 + 2380},
}

RULES = [
    # --- Income ---
    (r"Lønn fra AMETRA", "Income:Lonn:Ametra"),  # replaced by the payslip split if available
    (r"Lønn fra TWODAY", "Income:Lonn:Twoday"),
    (r"^Lønn fra|\bLønn\b", "Income:Lonn:Annet"),
    (r"Skatteetaten|Skatteinnkrev", "Income:Skatt:Tilbakebetaling"),
    (r"GJENSIDIGESTIFTELSEN|Kundeutbytte", "Income:Utbytte"),
    (r"ADYEN|FINNkode", "Income:Salg:Finn"),
    (r"OPPGJ@R AV KONTO", "Income:Renter"),

    # --- Bank / interest / fees ---
    (r"DEBETRENTER|RTE/PROV", "Expenses:Bolig:Renter"),
    (r"Ovf\. rente/omk", TRANSFER),
    (r"Debetrente", "Expenses:Gebyrer:Kredittkortrenter"),
    # Sparebanken Møre lists fees as Beskrivelse "Omkostninger" (AvtaleGiro/eFaktura
    # per-transaction fees, card annual fee, ...)
    (r"^Omkostninger", "Expenses:Gebyrer:Bank"),

    # --- Housing & utilities ---
    # --- Hytta (Resvegen 48B, Strandafjellet) ---
    (r"STRANDA KOMMUNE", "Expenses:Hytte:Kommunale-avgifter"),
    (r"(?s)Torild Berg.*Forsikring", "Expenses:Hytte:Forsikring"),
    # Torild Berg runs the sameie's finances: monthly garage electricity, yearly insurance
    (r"Torild Berg", "Expenses:Hytte:Strom"),

    (r"Ålesund kommune", "Expenses:Bolig:Kommunale-avgifter"),
    (r"WATTN", "Expenses:Bolig:Strom"),  # one bill for both home and the cabin
    (r"TAFJORD CONNECT", "Expenses:Bolig:Internett-TV"),
    (r"GJENSIDIGE FORSIKRING", "Expenses:Forsikring"),  # amounts not in AMOUNT_RULES
    (r"Trysethaugen Veglag", "Expenses:Bolig:Veglag"),
    (r"TRØNDERKLIMA|El 24 Ensiko|ELEKTROIMPORT|Megaflis|Jula|Biltema|Clas ?Ohl|Byggmakker|Montér|Maxbo|"
     r"Obs Bygg|Skeidar|IKEA|Jernia|Kid \d|Hareid R.?r",
     "Expenses:Bolig:Vedlikehold-innbo"),

    # --- Phone / subscriptions / media ---
    (r"TELENOR|Chilimobil", "Expenses:Abonnement:Mobil"),
    (r"NETFLIX|SPOTIFY|VIAPLAY|HBO|MAX\.COM|DISNEY|APPLE\.COM|GOOGLE \*|YOUTUBE|STORYTEL|"
     r"AUDIBLE|TV ?2|NRK", "Expenses:Abonnement:Strommetjenester"),
    (r"AFTENPOSTEN|SUNNMORSPOSTEN|VG\+|DN\.NO|SCHIBSTED|AMEDIA|POLARIS", "Expenses:Abonnement:Aviser"),
    (r"TEKNA", "Expenses:Abonnement:Fagforening"),
    (r"CHATGPT|OPENAI|ANTHROPIC|CLAUDE\.AI|GITHUB|MICROSOFT|ADOBE|DROPBOX|1PASSWORD",
     "Expenses:Abonnement:Programvare"),

    # --- Groceries ---
    (r"LAKRITS|GODTERI|SMÅGODT", "Expenses:Mat:Snacks-godteri"),
    (r"HELLOFRESH|GODTLEVERT|ODA\b|KOLONIAL", "Expenses:Mat:Matkasser"),
    (r"REMA|KIWI|EUROSPAR|SPAR\b|MENY|COOP|EXTRA\b|OBS\b|BUNNPRIS|JOKER|ICA\b|EUROCASH|"
     r"NÆRBUTIKK|BUNNPRIS|EUROPRIS|KOKKENS MATSENT|Buda As|Lidl|Willys|Hemköp|Hemkop",
     "Expenses:Mat:Dagligvarer"),

    # --- Eating out ---
    (r"MCD|BURGER KING|\bBK \d|PEPPES|DOMINO|KEBAB|PIZZA|CAFE|KAFE|KAFFE|ESPRESSO|STARBUCKS|"
     r"BAKERI|RESTAURANT|SUSHI|Pota Madre|Korv o Bread|FERDAMAT|SERVERING|BAR\b|PUB\b|"
     r"BIG BITE|Bjorlitoppen|Bjorli Toppen|BJORLI SERVICE|BURGER|FOODORA|WOLT|Kaffebaren|Arekebab",
     "Expenses:Mat:Restaurant-kafe"),

    # --- Transport / car ---
    (r"AutoSync", "Expenses:Bil:Leasing-abonnement"),
    (r"1-2-3 FLISNES|St1|ESSO|CIRCLE.?K|SHELL|UNO-X|YX\b|BEST\b", "Expenses:Bil:Drivstoff"),
    (r"WECHARGE|BILKRAFT|CHARGE365|CHEAP CHARGE|Mer Norway|EVINY|TESLA|MER NORGE|IONITY|RECHARGE|ELTON|PLUGSURFING|KORTLADING",
     "Expenses:Bil:Lading"),
    (r"EASYPARK|PARKSTER|PARKERI|TIME PARK|VALAKER|AIMO PARK|PARKLY|MOBILL|GALDHOEPIGGVEGEN|APCOA|ONEPARK|PARKERING|SKYTTEL|AUTOPASS|BOMPENGER|FJORD1|FERJE|NORLED",
     "Expenses:Bil:Bom-ferje-parkering"),
    (r"BILSERVICE|NORVE'S AUTOMO|THANSEN|DEKK|VERKSTED|MECA|BILPLEIE|VASK", "Expenses:Bil:Service"),
    (r"ENTUR|VY\b|BANENOR|NYX\*BaneNor|SJ\.SE|\bSJ\b|FRAM app|FLYTOGET|RUTER|SKYSS|ATB",
     "Expenses:Reise:Kollektiv-tog"),

    # --- Travel ---
    (r"NORWEGIAN AI|NORWEGIAN A$|norwegian\.co|SAS\b|WIDEROE|WIDERØE|FLYR", "Expenses:Reise:Fly"),
    (r"HOTEL|HOTELL|SCANDIC|RADISSON|TURISTSENTER|Leie av feriehjem|THON|CLARION|COMFORT|QUALITY|AIRBNB|BOOKING\.COM|CAMPING|HYTTE",
     "Expenses:Reise:Overnatting"),

    # --- Kids & activities ---
    (r"SPOND|HOOPIT|TURNGRUPPE|\bIL\b|IDRETTSLAG|FOTBALL|LANGRENN|SKOLELYST|SFO|"
     r"BARNEHAGE|KULTURSKOLE|SPEIDER|FORSKERFABRIKKEN|ORIENTERING|EQ TIMING|Lags konto|"
     r"^G2013|J2017|Startavgift", "Expenses:Barn:Aktiviteter"),
    (r"EXTRA LEKER|LEKER|TOY|BR-LEKER|LEKEKASSEN", "Expenses:Barn:Leker"),

    # --- Sport & outdoor ---
    (r"DJURNY|INTERSPORT|XXL|OSLOSPORTSLAGER|SPORT ?1|UNISPORT|FJELLSPORT|BIKESHOP|SYKKEL|"
     r"Runes Outstyr|4all Sport|ANTON SPORT|G-MAX|POWERKIT|SKISENTER|ALPIN|SUNNMORSALPAN|"
     r"STRANDA SKI|SKISTAR|HEISKORT|PADEL|TURISTFORENING|DNT\b|SKIHEIS|SPORT VILDMARK|SOMMERSKI|SKIDSPORT|BERGANS|"
     r"FINN ?Black Diamond|FINN ?Shimano", "Expenses:Fritid:Sport-friluft"),

    # --- Clothes ---
    (r"\bH ?& ?M\b|HM NO|CUBUS|DRESSMANN|KAPPAHL|LINDEX|ZARA|BIK BOK|VOLT|JACK & JONES|"
     r"BOOZT|ZALANDO|SKOMAKER|SKO\b|EUROSKO|NILSON|DNA\b", "Expenses:Klaer-sko"),

    # --- Health ---
    (r"HELSE .*HF|HELFO|APOTEK|VITUS|BOOTS|TANNL|TANNLEGE|LEGE|POLIKLINIKK|SYNSAM|FYSIO|OPTIKER|SPECSAVERS|BRILLE",
     "Expenses:Helse"),

    # --- Shopping misc ---
    (r"ELKJOP|ELKJØP|ELKJOEP|TEKNIKMAGASINET|POWER\b|KOMPLETT|NETONNET|PROSHOP|DUSTIN", "Expenses:Diverse:Elektronikk"),
    (r"NORLI|\bARK\b|BOKHANDEL|ADLIBRIS", "Expenses:Fritid:Boker"),
    (r"CDON|KLARNA\*POLARNOPYRET", "Expenses:Klaer-sko"),
    (r"NORMAL |SOESTRENE GRENE|SØSTRENE GRENE|PLANTASJEN|FARGERIKE|PORSGRUND|SMELLWELL|"
     r"NORDICNEST|KID INTERI|PLATOU|NOR TRONIC|OEDEGAARD ENGROS", "Expenses:Diverse:Husholdning"),
    (r"GAMEZONE|OUTLAND|STEAM|PLAYSTATION|NINTENDO", "Expenses:Fritid:Spill-hobby"),
    (r"SURDEIG|\bKURS\b(?!:)", "Expenses:Fritid:Kurs"),
    (r"HEMSLOJD|HEMSLÖJD|SECOND HAND", "Expenses:Diverse:Husholdning"),
    (r"KINDLE", "Expenses:Fritid:Boker"),
    (r"VITENSENTER|MUSEUM|KINO|BILLETT|TICKETMASTER", "Expenses:Fritid:Opplevelser"),
    (r"FRIS(Ø|OE)?R|FRISR\b|HAIR|BARBER", "Expenses:Diverse:Frisor"),
    (r"DYREKLINIKK|ZOO|FELLESKJ(Ø|OE)PET", "Expenses:Diverse:Dyr-hage"),
    (r"JYSK|RUSTA|LAGERHAUS|KITCHN|NB MOA", "Expenses:Diverse:Husholdning"),
    (r"KJELLCO|KJELL ?& ?CO", "Expenses:Diverse:Elektronikk"),
    (r"PANDURO", "Expenses:Fritid:Spill-hobby"),
    (r"POLARN O\.? ?PYRET|ARKET\b|KIRPPIS", "Expenses:Klaer-sko"),
    (r"NATURKOMPANIET|STADIUM|SPORT OUTLET|OUTNORTH", "Expenses:Fritid:Sport-friluft"),
    (r"ROSEGARDEN|GLASSKIOSK|OAKBERRY|SMOOTHIE ?XCHANGE|BRAUD", "Expenses:Mat:Restaurant-kafe"),
    (r"FRUKT OG TOBAKK", "Expenses:Mat:Snacks-godteri"),
    (r"TURNFORENING", "Expenses:Barn:Aktiviteter"),
    (r"Vipps|ZETTLE|SUMUP|iZettle", "Expenses:Diverse:Vipps-ukjent"),
]

# Incoming money from private persons that no rule above caught (friends
# paying their share, selling something, birthday money).
INCOME_RULES = [
    (r"Gratulerer|bursdag|julegave|Betaling utland", "Income:Gaver"),
    (r"immediate|Straksbetaling|Kreditoverføring|Vipps", "Income:Tilbakebetalinger"),
]

# Bank Norwegian "Merchant Category" fallback (regex on the category text,
# only used when RULES miss).
MCC = [
    (r"^Grocery Stores", "Expenses:Mat:Dagligvarer"),
    (r"^Eating places and Restaurants", "Expenses:Mat:Restaurant-kafe"),
    (r"^Fast Food Restaurants", "Expenses:Mat:Restaurant-kafe"),
    (r"^Drinking Places", "Expenses:Mat:Restaurant-kafe"),
    (r"^Bakeries", "Expenses:Mat:Restaurant-kafe"),
    (r"^Service Stations", "Expenses:Bil:Drivstoff"),
    (r"^Automated Fuel Dispensers", "Expenses:Bil:Drivstoff"),
    (r"^Parking Lots", "Expenses:Bil:Bom-ferje-parkering"),
    (r"^Bridge and Road Fees", "Expenses:Bil:Bom-ferje-parkering"),
    (r"^Ferries", "Expenses:Bil:Bom-ferje-parkering"),
    (r"^Lodging", "Expenses:Reise:Overnatting"),
    (r"^Airlines|^Norwegian Air|^SAS$", "Expenses:Reise:Fly"),
    (r"^RESTAURANTS|^CATERERS", "Expenses:Mat:Restaurant-kafe"),
    (r"HOTEL|^RADISSON|^SCANDIC", "Expenses:Reise:Overnatting"),
    (r"^LOCAL COMMUTER|^Local/Suburban|^BUS LINES", "Expenses:Reise:Kollektiv-tog"),
    (r"^BICYCLE SHOPS|^COMMERCIAL/PRO SPORTS|^Commercial Sports", "Expenses:Fritid:Sport-friluft"),
    (r"^MED/HEALTH", "Expenses:Helse"),
    (r"^LUMBER|^Lumber", "Expenses:Bolig:Vedlikehold-innbo"),
    (r"^TELECOMMUNICATION EQUIP", "Expenses:Diverse:Elektronikk"),
    (r"^CONTINUITY/SUBSCRIPTION|^CABLE/PAY TV|^Cable", "Expenses:Abonnement:Annet"),
    (r"^THEATRICAL|^Theatrical", "Expenses:Fritid:Opplevelser"),
    (r"^ARTIST/CRAFT", "Expenses:Fritid:Spill-hobby"),
    (r"^COURIER", "Expenses:Diverse:Husholdning"),
    (r"CLOTHING|WEAR STORES|ACCESS STORES", "Expenses:Klaer-sko"),
    (r"BARS/TAVERNS", "Expenses:Mat:Restaurant-kafe"),
    (r"HOME FURNISHING", "Expenses:Bolig:Vedlikehold-innbo"),
    (r"CAMERA", "Expenses:Diverse:Elektronikk"),
    (r"ENTERTAIN|AMUSEMENT|GOV'T SERV", "Expenses:Fritid:Opplevelser"),
    (r"HOBBY, TOY", "Expenses:Barn:Leker"),
    (r"GIFT, CARD|DEPARTMENT STORES|PIECE GOODS", "Expenses:Diverse:Husholdning"),
    (r"TRANSPORTATION SVCS", "Expenses:Reise:Kollektiv-tog"),
    (r"MEMBER ORGANIZATIONS", "Expenses:Fritid:Sport-friluft"),
    (r"CAR +TRUCK DEALERS", "Expenses:Diverse:Finn-kjop"),
    (r"^Passenger Railways", "Expenses:Reise:Kollektiv-tog"),
    (r"^Commuter Transport", "Expenses:Reise:Kollektiv-tog"),
    (r"^Taxicabs and Limousines", "Expenses:Reise:Taxi"),
    (r"^Sporting Goods Stores", "Expenses:Fritid:Sport-friluft"),
    (r"^Sports Apparel", "Expenses:Fritid:Sport-friluft"),
    (r"^Bicycle Shops", "Expenses:Fritid:Sport-friluft"),
    (r"^Family Clothing Stores", "Expenses:Klaer-sko"),
    (r"^Men’s and Women’s Clothing Stores", "Expenses:Klaer-sko"),
    (r"^Shoe Stores", "Expenses:Klaer-sko"),
    (r"^Drug Stores and Pharmacies", "Expenses:Helse"),
    (r"^Dentists", "Expenses:Helse"),
    (r"^Hardware Stores", "Expenses:Bolig:Vedlikehold-innbo"),
    (r"^Home Supply Warehouse Stores", "Expenses:Bolig:Vedlikehold-innbo"),
    (r"^Miscellaneous Home Furnishing Specia", "Expenses:Bolig:Vedlikehold-innbo"),
    (r"^Electronics Stores", "Expenses:Diverse:Elektronikk"),
    (r"^Book Stores", "Expenses:Fritid:Boker"),
    (r"^Direct Marketing", "Expenses:Abonnement:Annet"),
    (r"^Digital Goods", "Expenses:Abonnement:Annet"),
    (r"^Digital Goods", "Expenses:Abonnement:Annet"),
    (r"^Computer Software Stores", "Expenses:Abonnement:Programvare"),
    (r"^Airlines|^Norwegian Air|^SAS$", "Expenses:Reise:Fly"),
    (r"^RESTAURANTS|^CATERERS", "Expenses:Mat:Restaurant-kafe"),
    (r"HOTEL|^RADISSON|^SCANDIC", "Expenses:Reise:Overnatting"),
    (r"^LOCAL COMMUTER|^Local/Suburban|^BUS LINES", "Expenses:Reise:Kollektiv-tog"),
    (r"^BICYCLE SHOPS|^COMMERCIAL/PRO SPORTS|^Commercial Sports", "Expenses:Fritid:Sport-friluft"),
    (r"^MED/HEALTH", "Expenses:Helse"),
    (r"^LUMBER|^Lumber", "Expenses:Bolig:Vedlikehold-innbo"),
    (r"^TELECOMMUNICATION EQUIP", "Expenses:Diverse:Elektronikk"),
    (r"^CONTINUITY/SUBSCRIPTION|^CABLE/PAY TV|^Cable", "Expenses:Abonnement:Annet"),
    (r"^THEATRICAL|^Theatrical", "Expenses:Fritid:Opplevelser"),
    (r"^ARTIST/CRAFT", "Expenses:Fritid:Spill-hobby"),
    (r"^COURIER", "Expenses:Diverse:Husholdning"),
    (r"CLOTHING|WEAR STORES|ACCESS STORES", "Expenses:Klaer-sko"),
    (r"BARS/TAVERNS", "Expenses:Mat:Restaurant-kafe"),
    (r"HOME FURNISHING", "Expenses:Bolig:Vedlikehold-innbo"),
    (r"CAMERA", "Expenses:Diverse:Elektronikk"),
    (r"ENTERTAIN|AMUSEMENT|GOV'T SERV", "Expenses:Fritid:Opplevelser"),
    (r"HOBBY, TOY", "Expenses:Barn:Leker"),
    (r"GIFT, CARD|DEPARTMENT STORES|PIECE GOODS", "Expenses:Diverse:Husholdning"),
    (r"TRANSPORTATION SVCS", "Expenses:Reise:Kollektiv-tog"),
    (r"MEMBER ORGANIZATIONS", "Expenses:Fritid:Sport-friluft"),
    (r"CAR +TRUCK DEALERS", "Expenses:Diverse:Finn-kjop"),
    (r"^Automobile Parking", "Expenses:Bil:Bom-ferje-parkering"),
    (r"^Recreation Services", "Expenses:Fritid:Sport-friluft"),
    (r"^Hospitals|^Doctors|^Medical", "Expenses:Helse"),
    (r"^Motor vehicle supplies|^Automotive Parts", "Expenses:Bil:Service"),
    (r"^Used Merchandise", "Expenses:Klaer-sko"),
    (r"^Stationery Stores", "Expenses:Diverse:Husholdning"),
    (r"^Schools and Educational", "Expenses:Fritid:Kurs"),
    (r"^Candy, Nut|^Cigar Stores", "Expenses:Mat:Snacks-godteri"),
]
