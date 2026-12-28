"""Market headlines from the Economic Times RSS feeds.

Only the headline, its link and time are kept. Each run replaces the last list.
"""
import html
import re
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

FEEDS = [
    "https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
    "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms",
]
KEEP = 60
MAX_AGE = timedelta(days=4)   # covers a long weekend

# Names headlines use for each stock. A stock not listed is matched by its symbol.
NAMES = """
BHEL:BHEL|BIOCON:Biocon|ACUTAAS:Acutaas|CDSL:CDSL|CIPLA:Cipla|CROMPTON:Crompton|DELHIVERY:Delhivery|DLF:DLF|GRASIM:Grasim|DABUR:Dabur|COROMANDEL:Coromandel|COFORGE:Coforge|SAGILITY:Sagility|GAIL:GAIL
360ONE:360 ONE|ABB:ABB India|ABCAPITAL:Aditya Birla Capital|ADANIENSOL:Adani Energy|ADANIENT:Adani Enterprises|ADANIGREEN:Adani Green|ADANIPORTS:Adani Ports|ADANIPOWER:Adani Power|ALKEM:Alkem|AMBER:Amber Enterprises|AMBUJACEM:Ambuja Cement|ANANDRATHI:Anand Rathi|ANGELONE:Angel One|APARINDS:Apar Industries|APLAPOLLO:APL Apollo|APOLLOHOSP:Apollo Hospitals|ASHOKLEY:Ashok Leyland|ASIANPAINT:Asian Paints|ASTRAL:Astral Ltd|ATHERENERG:Ather|AUBANK:AU Small Finance,AU Bank|AUROPHARMA:Aurobindo|AXISBANK:Axis Bank
BAJAJ-AUTO:Bajaj Auto|BAJAJFINSV:Bajaj Finserv|BAJFINANCE:Bajaj Finance|BANDHANBNK:Bandhan Bank|BANKBARODA:Bank of Baroda|BANKINDIA:Bank of India|BDL:Bharat Dynamics|BEL:Bharat Electronics|BHARATFORG:Bharat Forge|BHARTIARTL:Bharti Airtel,Airtel|BLUESTARCO:Blue Star|BOSCHLTD:Bosch|BPCL:Bharat Petroleum|BRITANNIA:Britannia|BSE:BSE Ltd,BSE shares|CAMS:Computer Age Management|CANBK:Canara Bank|CGPOWER:CG Power|CHOLAFIN:Cholamandalam|COALINDIA:Coal India|COCHINSHIP:Cochin Shipyard|COLPAL:Colgate|CONCOR:Container Corporation|CUB:City Union Bank|CUMMINSIND:Cummins|DATAPATTNS:Data Patterns
DIVISLAB:Divi's,Divis Lab|DIXON:Dixon|DMART:DMart,Avenue Supermarts|DRREDDY:Dr Reddy,Dr. Reddy|EICHERMOT:Eicher|ENRIN:Siemens Energy|ETERNAL:Eternal,Zomato|FEDERALBNK:Federal Bank|FORCEMOT:Force Motors|FORTIS:Fortis|GLENMARK:Glenmark|GMRAIRPORT:GMR Airports|GODFRYPHLP:Godfrey Phillips|GODREJCP:Godrej Consumer|GODREJPROP:Godrej Properties|GVT&D:GE Vernova|HAL:Hindustan Aeronautics|HAVELLS:Havells|HCLTECH:HCLTech,HCL Tech|HDFCAMC:HDFC AMC|HDFCBANK:HDFC Bank|HDFCLIFE:HDFC Life|HEROMOTOCO:Hero MotoCorp|HINDALCO:Hindalco
HINDPETRO:HPCL,Hindustan Petroleum|HINDUNILVR:Hindustan Unilever,HUL|HINDZINC:Hindustan Zinc|HYUNDAI:Hyundai Motor India|ICICIBANK:ICICI Bank|ICICIGI:ICICI Lombard|ICICILIFE:ICICI Prudential Life,ICICI Pru Life|IDEA:Vodafone Idea|IDFCFIRSTB:IDFC First|INDHOTEL:Indian Hotels|INDIANB:Indian Bank|INDIGO:IndiGo,InterGlobe|INDUSINDBK:IndusInd|INDUSTOWER:Indus Towers|INFY:Infosys|INOXWIND:Inox Wind|IOC:Indian Oil|IRFC:Indian Railway Finance|ITC:ITC|JINDALSTEL:Jindal Steel|JIOFIN:Jio Financial|JSWENERGY:JSW Energy|JSWSTEEL:JSW Steel|JUBLFOOD:Jubilant FoodWorks
KALYANKJIL:Kalyan Jewellers|KARURVYSYA:Karur Vysya|KAYNES:Kaynes|KEI:KEI Industries|KFINTECH:KFin|KOTAKBANK:Kotak Mahindra Bank,Kotak Bank|KPITTECH:KPIT|LAURUSLABS:Laurus|LICHSGFIN:LIC Housing|LICI:Life Insurance Corporation,LIC shares|LODHA:Lodha|LT:Larsen,L&T|LTF:L&T Finance|LTM:LTIMindtree|LUPIN:Lupin|M&M:Mahindra & Mahindra,M&M|MAHABANK:Bank of Maharashtra|MANAPPURAM:Manappuram|MANKIND:Mankind|MARICO:Marico|MARUTI:Maruti|MAXHEALTH:Max Healthcare|MAZDOCK:Mazagon|MCX:MCX|MFSL:Max Financial|MOTHERSON:Motherson|MOTILALOFS:Motilal Oswal Financial|MPHASIS:Mphasis
MUTHOOTFIN:Muthoot Finance|NAM-INDIA:Nippon Life India|NATIONALUM:NALCO,National Aluminium|NAUKRI:Info Edge|NAVINFLUOR:Navin Fluorine|NBCC:NBCC|NESTLEIND:Nestle|NHPC:NHPC|NMDC:NMDC|NTPC:NTPC|NYKAA:Nykaa|OBEROIRLTY:Oberoi Realty|OFSS:Oracle Financial|OIL:Oil India|ONGC:ONGC|PAGEIND:Page Industries|PATANJALI:Patanjali|PAYTM:Paytm|PERSISTENT:Persistent|PETRONET:Petronet|PFC:Power Finance,PFC|PGEL:PG Electroplast|PHOENIXLTD:Phoenix Mills|PIDILITIND:Pidilite|PIIND:PI Industries|PNB:Punjab National Bank,PNB|PNBHOUSING:PNB Housing|POLICYBZR:PB Fintech,Policybazaar
POLYCAB:Polycab|POWERGRID:Power Grid|POWERINDIA:Hitachi Energy|PREMIERENE:Premier Energies|PRESTIGE:Prestige Estates|RADICO:Radico|RBLBANK:RBL Bank|RECLTD:REC Ltd,REC shares|RELIANCE:Reliance Industries,RIL|RVNL:RVNL,Rail Vikas|SAIL:SAIL,Steel Authority|SBICARD:SBI Card|SBILIFE:SBI Life|SBIN:State Bank of India,SBI|SHREECEM:Shree Cement|SHRIRAMFIN:Shriram Finance|SIEMENS:Siemens|SOLARINDS:Solar Industries|SONACOMS:Sona BLW,Sona Comstar|SRF:SRF|SUNPHARMA:Sun Pharma|SUPREMEIND:Supreme Industries|SUZLON:Suzlon|SWIGGY:Swiggy|SYRMA:Syrma
TATACONSUM:Tata Consumer|TATAELXSI:Tata Elxsi|TATAPOWER:Tata Power|TATASTEEL:Tata Steel|TCS:TCS,Tata Consultancy|TECHM:Tech Mahindra|TIINDIA:Tube Investments|TITAN:Titan|TMPV:Tata Motors Passenger,Tata Motors PV|TORNTPHARM:Torrent Pharma|TRENT:Trent|TVSMOTOR:TVS Motor|UJJIVANSFB:Ujjivan|ULTRACEMCO:UltraTech|UNIONBANK:Union Bank of India|UNITDSPR:United Spirits|UNOMINDA:Uno Minda|UPL:UPL|VBL:Varun Beverages|VEDL:Vedanta|VMM:Vishal Mega Mart|VOLTAS:Voltas|WAAREEENER:Waaree Energies|WIPRO:Wipro|YESBANK:Yes Bank|ZYDUSLIFE:Zydus
"""
ALIASES = dict((item.split(":")[0], item.split(":")[1].split(","))
               for item in NAMES.strip().replace("\n", "|").split("|"))


def short_name(company):
    return re.sub(r"\s+(Ltd\.?|Limited)$", "", company.strip())


def stocks_in(title, symbols, companies=None):
    """Symbols named in a headline. Longer names win: "SBI Life" is not SBI."""
    found, spans = [], []
    companies = companies or {}
    names = [(n, s) for s in symbols
             for n in ALIASES.get(s) or [x for x in (short_name(companies.get(s, "")), s) if x]]
    for name, symbol in sorted(names, key=lambda x: -len(x[0])):
        for m in re.finditer(rf"(?<![A-Za-z0-9&]){re.escape(name)}(?![A-Za-z0-9&])", title):
            if any(a < m.end() and m.start() < b for a, b in spans):
                continue
            spans.append(m.span())
            if symbol not in found:
                found.append(symbol)
    return found


def parse(xml, symbols, companies=None):
    out = []
    for item in ET.fromstring(xml).iter("item"):
        title = html.unescape((item.findtext("title") or "").strip())
        link = (item.findtext("link") or "").strip().replace("http://", "https://", 1)
        if not title or not link.startswith("https://economictimes.indiatimes.com/"):
            continue
        try:
            at = parsedate_to_datetime(item.findtext("pubDate").strip())
            if at.tzinfo is None:
                at = at.replace(tzinfo=timezone(timedelta(hours=5, minutes=30)))
        except Exception:
            continue
        out.append({"title": title[:220], "link": link, "time": at.isoformat(),
                    "stocks": stocks_in(title, symbols, companies)[:4]})
    return out


def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (personal screener)"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read(2_000_000)


def latest(symbols, fetch=_get, now=None, names=None):
    """Newest headlines first. Empty if no feed could be read."""
    now = now or datetime.now(timezone.utc)
    items = {}
    for url in FEEDS:
        try:
            for item in parse(fetch(url), symbols, names):
                if now - datetime.fromisoformat(item["time"]) <= MAX_AGE:
                    items[item["link"]] = item
        except Exception as e:
            print(f"  a news feed failed ({type(e).__name__} {getattr(e, 'code', '')})")
    newest = sorted(items.values(), key=lambda x: datetime.fromisoformat(x["time"]), reverse=True)
    print(f"News: {len(newest[:KEEP])} headlines")
    return newest[:KEEP]
