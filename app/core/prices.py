# free signals: https://194-242-56-10.sslip.io/m/gh
"""Price history and quotes with fallbacks, for NSE and BSE.

Daily history:  Yahoo Finance (SYMBOL.NS, or SYMBOL.BO for BSE-only stocks)  ->  Screener.in price chart.
Long history:   Yahoo daily bars back to listing (period1=...), with dividend/split-adjusted closes.
Intraday bars:  Yahoo Finance 1m/5m (Kite MCP has no candle permission on a personal login).
Global cues:    Yahoo (S&P 500, Nasdaq, Nikkei, Hang Seng, USD/INR, Brent, gold, US 10-year).
"""
import math
import time
from datetime import datetime, timezone

from . import net

Y_HOSTS = ("https://query2.finance.yahoo.com", "https://query1.finance.yahoo.com")
INDEX_YAHOO = {"NIFTY 50": "^NSEI", "NIFTY BANK": "^NSEBANK", "SENSEX": "^BSESN", "INDIA VIX": "^INDIAVIX",
               "NIFTY 500": "^CRSLDX", "NIFTY IT": "^CNXIT", "NIFTY NEXT 50": "^NSMIDCP"}

GLOBAL = [("S&P 500", "^GSPC", "US"), ("Nasdaq", "^IXIC", "US"), ("Nikkei 225", "^N225", "Japan"),
          ("Hang Seng", "^HSI", "Hong Kong"), ("USD / INR", "INR=X", "Rupee: higher = weaker rupee"),
          ("Brent crude", "BZ=F", "US$ a barrel"), ("Gold", "GC=F", "US$ an ounce"),
          ("US 10-year yield", "^TNX", "%")]


def ysym(symbol, exchange=None):
    s = symbol.upper()
    if s in INDEX_YAHOO:
        return INDEX_YAHOO[s]
    if s.startswith("^") or s.endswith((".NS", ".BO")) or "=" in s:
        return s
    return s.replace("&", "%26") + (".BO" if exchange == "BSE" else ".NS")


def yahoo_chart(symbol, rng="2y", interval="1d", exchange=None):
    """Yahoo bars. exchange='BSE' asks for the BSE listing; otherwise NSE first, then BSE."""
    s = symbol.upper()
    if exchange == "BSE":
        d = _yahoo_chart(ysym(s, "BSE"), rng, interval)
        d["symbol"], d["exchange"] = s, "BSE"
        return d
    try:
        d = _yahoo_chart(ysym(s), rng, interval)
        d["symbol"], d["exchange"] = s, "NSE"
        return d
    except net.FetchError:
        if s in INDEX_YAHOO or s.startswith("^") or s.endswith((".NS", ".BO")) or "=" in s:
            raise
        d = _yahoo_chart(ysym(s, "BSE"), rng, interval)
        d["symbol"], d["exchange"] = s, "BSE"
        return d


def _yahoo_chart(ys, rng="2y", interval="1d", period1=None):
    last = None
    q = ("period1=%d&period2=%d" % (period1, int(time.time()) + 86400)) if period1 is not None else "range=" + rng
    for host in Y_HOSTS:
        url = "%s/v8/finance/chart/%s?%s&interval=%s&includePrePost=false&events=div%%7Csplit" % (
            host, ys.replace("^", "%5E"), q, interval)
        try:
            d = net.fetch_json(url, ttl=300 if interval != "1d" else 3600, ua="Mozilla/5.0", retries=0)
        except net.FetchError as e:
            last = e
            continue
        return parse_yahoo(d, ys, url)
    raise last or net.FetchError("Yahoo has no data for %s" % ys)


def parse_yahoo(d, symbol, url=""):
    res = ((d or {}).get("chart") or {}).get("result") or []
    if not res or not res[0].get("timestamp"):
        raise net.FetchError("Yahoo has no bars for %s" % symbol)
    r = res[0]
    q = (r.get("indicators") or {}).get("quote", [{}])[0]
    adj = ((r.get("indicators") or {}).get("adjclose") or [{}])[0].get("adjclose") or []
    off = int((r.get("meta") or {}).get("gmtoffset") or 19800)
    bars = []
    for i, ts in enumerate(r["timestamp"]):
        o, h, l, c, v = (q.get(k, [None])[i] if i < len(q.get(k, [])) else None for k in
                         ("open", "high", "low", "close", "volume"))
        if c is None or o is None or (isinstance(c, float) and math.isnan(c)):
            continue
        t = datetime.fromtimestamp(ts + off, timezone.utc).replace(tzinfo=None)
        b = {"t": t.strftime("%Y-%m-%d %H:%M"), "d": t.strftime("%Y-%m-%d"), "o": o, "h": h, "l": l,
             "c": c, "v": v or 0}
        a = adj[i] if i < len(adj) else None
        if a is not None and not (isinstance(a, float) and math.isnan(a)):
            b["a"] = a
        bars.append(b)
    meta = r.get("meta") or {}
    divs = sorted(((r.get("events") or {}).get("dividends") or {}).values(), key=lambda x: x.get("date", 0))
    ys = symbol.upper().replace("%26", "&")
    return {"symbol": symbol.upper(), "bars": bars, "price": meta.get("regularMarketPrice"),
            "prev_close": meta.get("chartPreviousClose") or meta.get("previousClose"),
            "name": meta.get("longName") or meta.get("shortName"),
            "dividends": [{"d": datetime.fromtimestamp(x["date"] + off, timezone.utc).strftime("%Y-%m-%d"),
                           "amount": x.get("amount")} for x in divs if x.get("date")],
            "source": net.src("Yahoo Finance", "https://finance.yahoo.com/quote/%s/" % ys)}


def long_history(symbol, years=20, exchange=None):
    """Daily bars for up to `years` years (back to listing), with adjusted closes in 'a'."""
    p1 = int(time.time() - years * 365.25 * 86400)
    tries = [ysym(symbol, exchange)] if exchange == "BSE" or symbol.upper() in INDEX_YAHOO else \
        [ysym(symbol), ysym(symbol, "BSE")]
    last = None
    for ys in tries:
        try:
            d = _yahoo_chart(ys, period1=p1)
            d["exchange"] = "BSE" if ys.endswith(".BO") else "NSE"
            return d
        except net.FetchError as e:
            last = e
    raise last


def screener_daily(symbol, days=730, screener_id=None):
    """Fallback daily closes from Screener.in's price chart (close + volume only)."""
    from . import screener
    import re
    html = net.fetch(screener.page_url(screener_id or symbol), ttl=6 * 3600)
    m = re.search(r'data-company-id="(\d+)"', html)
    if not m:
        raise net.FetchError("Screener has no chart for %s" % symbol)
    url = "%s/api/company/%s/chart/?q=Price-Volume&days=%d&consolidated=true" % (screener.BASE, m.group(1), days)
    d = net.fetch_json(url, ttl=6 * 3600)
    return parse_screener_chart(d, symbol, screener.page_url(screener_id or symbol))


def parse_screener_chart(d, symbol, page):
    price, vol = [], {}
    for ds in d.get("datasets", []):
        if ds.get("metric") == "Price":
            price = ds.get("values") or []
        elif ds.get("metric") == "Volume":
            vol = {v[0]: v[1] for v in ds.get("values") or []}
    bars = []
    for day, c in price:
        try:
            c = float(c)
        except (TypeError, ValueError):
            continue
        v = vol.get(day)
        try:
            v = float(v) if v is not None else 0
        except (TypeError, ValueError):
            v = 0
        bars.append({"t": day + " 15:30", "d": day, "o": c, "h": c, "l": c, "c": c, "v": v})
    if not bars:
        raise net.FetchError("Screener chart empty for %s" % symbol)
    return {"symbol": symbol.upper(), "bars": bars, "price": bars[-1]["c"], "prev_close": bars[-2]["c"] if len(bars) > 1 else None,
            "close_only": True, "source": net.src("Screener.in price chart", page)}


def daily(symbol, rng="2y", screener_id=None, exchange=None):
    """Daily bars with the first source that answers. Returns dict with `bars`, `source`, `fallbacks`."""
    tried = []
    try:
        d = yahoo_chart(symbol, rng, "1d", exchange)
        if len(d["bars"]) >= 30:
            d["fallbacks"] = tried
            return d
        tried.append("Yahoo: only %d bars" % len(d["bars"]))
    except net.FetchError as e:
        tried.append("Yahoo: %s" % e)
    if symbol.upper() in INDEX_YAHOO:
        raise net.FetchError("; ".join(tried))
    try:
        d = screener_daily(symbol, {"1y": 365, "2y": 730, "5y": 1830, "10y": 3660}.get(rng, 730), screener_id)
        d["fallbacks"] = tried
        return d
    except net.FetchError as e:
        tried.append("Screener: %s" % e)
    raise net.FetchError("No price history for %s (%s)" % (symbol, "; ".join(tried)))


def intraday(symbol, interval="5m", rng="5d", exchange=None):
    return yahoo_chart(symbol, rng, interval, exchange)


def sessions(bars):
    """Group intraday bars by day -> {date: [bars]} keeping only 09:15-15:30 IST."""
    out = {}
    for b in bars:
        hm = b["t"][11:16]
        if "09:15" <= hm < "15:30":
            out.setdefault(b["d"], []).append(b)
    return out


def global_cues():
    """World markets, rupee, crude and gold: one small Yahoo request each (cached 5 minutes)."""
    rows, errs = [], []
    for name, ys, note in GLOBAL:
        try:
            d = _yahoo_chart(ys, "5d", "1d")
            p, pc = d.get("price"), d.get("prev_close")
            if len(d["bars"]) >= 2:
                pc = d["bars"][-2]["c"]
            rows.append({"name": name, "symbol": ys, "note": note, "price": p, "prev_close": pc,
                         "change_pct": round((p / pc - 1) * 100, 2) if p and pc else None,
                         "source": d["source"]})
        except net.FetchError as e:
            errs.append("%s: %s" % (name, e))
    return {"rows": rows, "errors": errs}
