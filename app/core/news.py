# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""News for Indian stocks: Google News (India edition) RSS per company, NSE
corporate announcements, and Economic Times Markets RSS for the market view."""
import html as _html
import re
import urllib.parse
from datetime import datetime
from email.utils import parsedate_to_datetime

from . import net, nse

ET_MARKETS = "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"

TAGS = [
    ("results", r"\b(q[1-4]|results?|earnings|profit|revenue|ebitda|quarter)\b"),
    ("dividend", r"\b(dividend|bonus|split|buyback|record date)\b"),
    ("deal", r"\b(acquir|merger|stake|deal|order win|bags order|contract|jv)\w*"),
    ("rating", r"\b(upgrade|downgrade|target price|buy rating|sell rating|brokerage|outperform|underperform)\b"),
    ("regulatory", r"\b(sebi|rbi|penalty|probe|notice|ban|gst|tax demand|income tax)\b"),
    ("promoter", r"\b(promoter|pledge|insider|block deal|bulk deal)\b"),
    ("ipo", r"\b(ipo|listing|gmp|subscribed)\b"),
    ("macro", r"\b(fii|dii|fpi|inflation|repo|budget|rupee|crude|nifty|sensex)\b"),
]


def tag(text):
    t = (text or "").lower()
    return [k for k, rx in TAGS if re.search(rx, t)]


def _rss(xml, source_name, limit=20):
    out = []
    for it in re.findall(r"<item>(.*?)</item>", xml, re.S)[:limit]:
        g = lambda k: (re.search(r"<%s[^>]*>(.*?)</%s>" % (k, k), it, re.S) or [None, ""])[1]
        title = _html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", g("title"))).strip()
        link = _html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", g("link"))).strip()
        pub = g("pubDate").strip()
        src_m = re.search(r"<source[^>]*>(.*?)</source>", it, re.S)
        publisher = _html.unescape(src_m.group(1)).strip() if src_m else source_name
        desc = re.sub(r"<[^>]+>", " ", _html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", g("description"))))
        try:
            t = parsedate_to_datetime(pub).astimezone(net.IST).isoformat()
        except (TypeError, ValueError):
            t = None
        if title and link.startswith("http"):
            out.append({"time": t, "title": title, "link": link, "source": publisher,
                        "summary": re.sub(r"\s+", " ", desc).strip()[:300] if source_name != "Google News" else "",
                        "tags": tag(title)})
    return out


def google_news(query, limit=12):
    url = "https://news.google.com/rss/search?q=%s&hl=en-IN&gl=IN&ceid=IN:en" % urllib.parse.quote_plus(query + " when:7d")
    return _rss(net.fetch(url, ttl=900), "Google News", limit)


def stock_news(symbol, name=None, days=7, label=None):
    """Google News for the company plus its NSE filings. symbol=None (BSE-only stock): news only."""
    items, errors = [], []
    label = label or symbol
    q = '"%s" (share OR stock OR shares)' % (name or symbol or label)
    try:
        for i in google_news(q):
            i["symbol"] = label
            i["kind"] = "news"
            items.append(i)
    except net.FetchError as e:
        errors.append("Google News: %s" % e)
    if symbol:
        try:
            for a in nse.announcements(symbol, days)[:15]:
                a["kind"] = "filing"
                a["symbol"] = label
                a["tags"] = tag((a.get("title") or "") + " " + (a.get("summary") or ""))
                items.append(a)
        except net.FetchError as e:
            errors.append("NSE filings: %s" % e)
    items.sort(key=lambda x: x.get("time") or "", reverse=True)
    return {"items": items, "errors": errors}


def market_news(limit=20):
    try:
        return _rss(net.fetch(ET_MARKETS, ttl=900), "Economic Times", limit)
    except net.FetchError:
        return google_news("Sensex Nifty stock market", limit)


def short_name(n):
    n = re.sub(r"\b(Limited|Ltd\.?|Industries|Corporation|Company|India)\b", "", n or "", flags=re.I)
    return re.sub(r"\s+", " ", n).strip() or None


def since(items, hours):
    cut = net.now_ist().timestamp() - hours * 3600
    out = []
    for i in items:
        try:
            if datetime.fromisoformat(i["time"]).timestamp() >= cut:
                out.append(i)
        except (TypeError, ValueError, KeyError):
            out.append(i)
    return out
