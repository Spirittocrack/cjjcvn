# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""NSE India public website data (www.nseindia.com, nsearchives, niftyindices).

All functions return plain dicts/lists and include a `source` record with the
public page a person can open to check the number.
"""
import csv
import io
import re
from datetime import datetime, timedelta

from . import net

BASE = "https://www.nseindia.com"
H = {"Accept": "application/json, text/plain, */*", "Referer": BASE + "/"}

PAGE_QUOTE = BASE + "/get-quotes/equity?symbol=%s"
PAGE_FIIDII = BASE + "/reports/fii-dii"
PAGE_DEALS = BASE + "/report-detail/display-bulk-and-block-deals"
PAGE_IPO = BASE + "/market-data/all-upcoming-issues-ipo"
PAGE_IPO_PAST = BASE + "/market-data/all-upcoming-issues-ipo"
PAGE_EVENTS = BASE + "/companies-listing/corporate-filings-event-calendar"
PAGE_ANN = BASE + "/companies-listing/corporate-filings-announcements"
PAGE_SHP = BASE + "/companies-listing/corporate-filings-shareholding-pattern"
PAGE_HOLIDAYS = BASE + "/resources/exchange-communication-holidays"
PAGE_INDICES = BASE + "/market-data/live-market-indices"
PAGE_MOVERS = BASE + "/market-data/top-gainers-losers"

SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9&\-]{0,19}$")


def _num(v):
    if v in (None, "", "-"):
        return None
    try:
        return float(str(v).replace(",", ""))
    except ValueError:
        return None


def _get(path, ttl=60):
    return net.fetch_json(BASE + path, headers=H, ttl=ttl)


def _dmy(d):
    return d.strftime("%d-%m-%Y")


# ------------------------------------------------------------------ quote

def quote(symbol):
    """Live (or last close) quote from NSE for one equity symbol."""
    s = symbol.upper()
    url = BASE + "/api/NextApi/apiClient/GetQuoteApi?functionName=getSymbolData&marketType=N&series=EQ&symbol=" + s
    d = net.fetch_json(url, headers=dict(H, Referer=PAGE_QUOTE % s), ttl=20)
    return parse_quote(d, s)


SYMBOL_CHANGES = "https://nsearchives.nseindia.com/content/equities/symbolchange.csv"


def parse_symbol_changes(text):
    """NSE's list of renamed symbols -> {old: (new, company, date)}."""
    out = {}
    for row in csv.reader(io.StringIO(text)):
        if len(row) >= 4 and row[1].strip() and row[2].strip():
            out[row[1].strip().upper()] = (row[2].strip().upper(), row[0].strip(), row[3].strip())
    return out


def renamed(symbol):
    """Follow NSE's symbol-change list (e.g. TATAMOTORS -> TMPV). Returns (new, company, date) or None."""
    m = parse_symbol_changes(net.fetch(SYMBOL_CHANGES, ttl=86400))
    cur, seen, hit = symbol.upper(), set(), None
    while cur in m and cur not in seen:
        seen.add(cur)
        hit = m[cur]
        cur = hit[0]
    return hit


def parse_quote(d, s):
    rows = (d or {}).get("equityResponse") or []
    if not rows or not (rows[0].get("metaData") or {}).get("symbol"):
        raise net.FetchError("NSE has no equity quote for %s" % s)
    r = rows[0]
    m, t, p, si = r.get("metaData") or {}, r.get("tradeInfo") or {}, r.get("priceInfo") or {}, r.get("secInfo") or {}
    price = _num(t.get("lastPrice")) or _num(m.get("closePrice"))
    prev = _num(m.get("previousClose"))
    band = str(p.get("priceBand") or "")
    lo_c = hi_c = None
    mm = re.match(r"^\s*([\d.]+)\s*-\s*([\d.]+)\s*$", band)
    if mm:
        lo_c, hi_c = float(mm.group(1)), float(mm.group(2))
    return {
        "symbol": s, "name": m.get("companyName"), "isin": m.get("isinCode"),
        "price": price, "prev_close": prev, "open": _num(m.get("open")),
        "high": _num(m.get("dayHigh")), "low": _num(m.get("dayLow")),
        "change_pct": _num(m.get("pChange")), "vwap": _num(m.get("averagePrice")),
        "volume": _num(t.get("totalTradedVolume")), "value": _num(t.get("totalTradedValue")),
        "market_cap": _num(t.get("totalMarketCap")), "free_float_mcap": _num(t.get("ffmc")),
        "delivery_pct": _num(t.get("deliveryToTradedQuantity")), "face_value": _num(t.get("faceValue")),
        "year_high": _num(p.get("yearHigh")), "year_low": _num(p.get("yearLow")),
        "tick_size": _num(p.get("tickSize")) or 0.05, "circuit_low": lo_c, "circuit_high": hi_c,
        "volatility_annual": _num(p.get("cmAnnualVolatility")),
        "pe": _num(si.get("pdSymbolPe")), "sector_pe": _num(si.get("pdSectorPe")),
        "sector": (si.get("sector") or "").strip() or None, "industry": (si.get("basicIndustry") or "").strip() or None,
        "index": (si.get("index") or "").strip() or None, "indices": si.get("indexList") or [],
        "listing_date": (si.get("listingDate") or "")[:11] or None,
        "as_of": r.get("lastUpdateTime") or d.get("lastUpdateTime"),
        "source": net.src("NSE quote", PAGE_QUOTE % s),
    }


# ------------------------------------------------------------------ market

def market_status():
    d = _get("/api/marketStatus", ttl=30)
    cm = next((x for x in d.get("marketState", []) if x.get("market") == "Capital Market"), {})
    return {"status": cm.get("marketStatus"), "message": cm.get("marketStatusMessage"),
            "trade_date": cm.get("tradeDate"), "nifty": cm.get("last"), "nifty_pct": cm.get("percentChange"),
            "source": net.src("NSE market status", BASE)}


WANTED_INDICES = ["NIFTY 50", "NIFTY NEXT 50", "NIFTY 100", "NIFTY MIDCAP 150", "NIFTY SMALLCAP 250",
                  "NIFTY 500", "NIFTY BANK", "NIFTY IT", "NIFTY PHARMA", "NIFTY AUTO", "NIFTY FMCG",
                  "NIFTY METAL", "NIFTY REALTY", "NIFTY PSU BANK", "NIFTY ENERGY", "INDIA VIX"]


def indices():
    d = _get("/api/allIndices", ttl=60)
    return parse_indices(d)


def parse_indices(d):
    by = {x.get("index"): x for x in d.get("data", [])}
    out = []
    for name in WANTED_INDICES:
        x = by.get(name)
        if not x:
            continue
        out.append({"index": name, "last": _num(x.get("last")), "change_pct": _num(x.get("percentChange")),
                    "prev_close": _num(x.get("previousClose")), "year_high": _num(x.get("yearHigh")),
                    "year_low": _num(x.get("yearLow")), "pe": _num(x.get("pe")), "pb": _num(x.get("pb")), "dy": _num(x.get("dy")),
                    "advances": _num(x.get("advances")), "declines": _num(x.get("declines")),
                    "change_30d": _num(x.get("perChange30d")), "change_365d": _num(x.get("perChange365d"))})
    return {"indices": out, "source": net.src("NSE live indices", PAGE_INDICES)}


def movers(kind="gainers", group="NIFTY"):
    if kind not in ("gainers", "loosers"):
        raise ValueError(kind)
    d = _get("/api/live-analysis-variations?index=" + kind, ttl=60)
    rows = ((d.get(group) or {}).get("data")) or []
    return {"rows": [{"symbol": r.get("symbol"), "price": _num(r.get("ltp")), "change_pct": _num(r.get("perChange")),
                      "prev_close": _num(r.get("prev_price")), "turnover": r.get("turnover")} for r in rows[:15]],
            "source": net.src("NSE top %s" % ("gainers" if kind == "gainers" else "losers"), PAGE_MOVERS)}


def holidays():
    d = _get("/api/holiday-master?type=trading", ttl=86400)
    out = []
    for h in d.get("CM", []):
        try:
            out.append({"date": datetime.strptime(h["tradingDate"], "%d-%b-%Y").strftime("%Y-%m-%d"),
                        "name": h.get("description")})
        except (KeyError, ValueError):
            continue
    return out


# ------------------------------------------------------------------ FII / DII

def fii_dii():
    d = _get("/api/fiidiiTradeReact", ttl=600)
    return parse_fii_dii(d)


def parse_fii_dii(d):
    rows = []
    for r in d or []:
        rows.append({"category": "FII/FPI" if "FII" in str(r.get("category")) else r.get("category"),
                     "date": r.get("date"), "buy_cr": _num(r.get("buyValue")),
                     "sell_cr": _num(r.get("sellValue")), "net_cr": _num(r.get("netValue"))})
    return {"rows": rows, "unit": "Rs crore, cash market (NSE + BSE + MSEI, provisional)",
            "source": net.src("NSE FII/DII trading activity", PAGE_FIIDII)}


# ------------------------------------------------------------------ deals (big players)

def deals_today():
    d = _get("/api/snapshot-capital-market-largedeal", ttl=600)
    return parse_deals_today(d)


def parse_deals_today(d):
    def rows(key, kind):
        return [{"kind": kind, "date": r.get("date"), "symbol": r.get("symbol"), "name": r.get("name"),
                 "client": r.get("clientName"), "side": (r.get("buySell") or "").upper(),
                 "qty": _num(r.get("qty")), "price": _num(r.get("watp"))} for r in d.get(key) or []]
    return {"as_of": d.get("as_on_date"), "rows": rows("BULK_DEALS_DATA", "bulk") + rows("BLOCK_DEALS_DATA", "block"),
            "source": net.src("NSE bulk & block deals", PAGE_DEALS)}


def deals_history(days=30, symbol=None, kind="bulk_deals"):
    if kind not in ("bulk_deals", "block_deals"):
        raise ValueError(kind)
    to = net.now_ist()
    fr = to - timedelta(days=days)
    q = "/api/historicalOR/bulk-block-short-deals?optionType=%s&from=%s&to=%s" % (kind, _dmy(fr), _dmy(to))
    if symbol:
        q += "&symbol=" + symbol.upper()
    d = _get(q, ttl=1800)
    return parse_deals_history(d, "bulk" if kind == "bulk_deals" else "block")


def parse_deals_history(d, kind="bulk"):
    out = []
    for r in d.get("data") or []:
        out.append({"kind": kind, "date": r.get("BD_DT_DATE"), "symbol": r.get("BD_SYMBOL"),
                    "name": r.get("BD_SCRIP_NAME"), "client": r.get("BD_CLIENT_NAME"),
                    "side": (r.get("BD_BUY_SELL") or "").upper(), "qty": _num(r.get("BD_QTY_TRD")),
                    "price": _num(r.get("BD_TP_WATP"))})
    return {"rows": out, "source": net.src("NSE bulk & block deals (history)", PAGE_DEALS)}


# ------------------------------------------------------------------ corporate info

def events(days=14):
    to = net.now_ist() + timedelta(days=days)
    q = "/api/event-calendar?index=equities&from_date=%s&to_date=%s" % (_dmy(net.now_ist()), _dmy(to))
    d = _get(q, ttl=3600)
    return {"rows": [{"symbol": e.get("symbol"), "company": e.get("company"), "purpose": e.get("purpose"),
                      "detail": e.get("bm_desc"), "date": e.get("date")} for e in d or []],
            "source": net.src("NSE event calendar (board meetings)", PAGE_EVENTS)}


def corporate_actions(symbol):
    """Dividends, splits, bonuses and buybacks NSE has recorded for this stock (newest first)."""
    d = _get("/api/corporates-corporateActions?index=equities&symbol=" + symbol.upper(), ttl=86400)
    out = []
    for r in d or []:
        out.append({"ex_date": r.get("exDate"), "subject": r.get("subject"), "record_date": r.get("recDate")})
    return {"rows": out[:40], "source": net.src("NSE corporate actions", BASE + "/companies-listing/corporate-filings-actions")}


def announcements(symbol, days=30):
    s = symbol.upper()
    to = net.now_ist()
    q = "/api/corporate-announcements?index=equities&symbol=%s&from_date=%s&to_date=%s" % (
        s, _dmy(to - timedelta(days=days)), _dmy(to))
    d = _get(q, ttl=900)
    return parse_announcements(d)


def parse_announcements(d):
    out = []
    for a in d or []:
        t = None
        try:
            t = datetime.strptime(a.get("an_dt") or a.get("sort_date") or "", "%d-%b-%Y %H:%M:%S").replace(
                tzinfo=net.IST).isoformat()
        except ValueError:
            pass
        out.append({"time": t, "symbol": a.get("symbol"), "title": a.get("desc"),
                    "summary": a.get("attchmntText"), "link": a.get("attchmntFile") or PAGE_ANN,
                    "source": "NSE filing"})
    return out


def shareholding(symbol):
    d = _get("/api/corporate-share-holdings-master?index=equities&symbol=" + symbol.upper(), ttl=86400)
    out = []
    for r in (d or [])[:8]:
        out.append({"quarter": r.get("date"), "promoter_pct": _num(r.get("pr_and_prgrp")),
                    "public_pct": _num(r.get("public_val")), "employee_trust_pct": _num(r.get("employeeTrusts")),
                    "filed": r.get("submissionDate"), "xbrl": r.get("xbrl")})
    return {"rows": out, "source": net.src("NSE shareholding pattern", PAGE_SHP)}


# ------------------------------------------------------------------ IPOs

def ipos():
    cur = _get("/api/ipo-current-issue", ttl=900)
    up = _get("/api/all-upcoming-issues?category=ipo", ttl=900)
    past = _get("/api/public-past-issues", ttl=3600)
    return parse_ipos(cur, up, past)


def _ipo_row(r, status):
    return {"status": status, "symbol": r.get("symbol"), "company": r.get("companyName") or r.get("company"),
            "type": r.get("securityType") or r.get("series"), "open": r.get("issueStartDate") or r.get("ipoStartDate"),
            "close": r.get("issueEndDate") or r.get("ipoEndDate"), "price_range": r.get("issuePrice") if status != "listed" else r.get("priceRange"),
            "issue_price": _num(r.get("issuePrice")) if status == "listed" else None,
            "listing_date": r.get("listingDate"), "subscribed_x": _num(r.get("noOfTime")),
            "issue_size": r.get("issueSize")}


def parse_ipos(cur, up, past):
    rows = [_ipo_row(r, "open") for r in cur or []] + [_ipo_row(r, "upcoming") for r in up or []]
    listed = []
    for r in past or []:
        row = _ipo_row(r, "listed")
        try:
            row["_ld"] = datetime.strptime(row["listing_date"] or "", "%d-%b-%Y")
        except ValueError:
            continue
        try:   # NSE's past-issues list also carries rights issues / re-listings: an IPO lists within days of closing
            if (row["_ld"] - datetime.strptime(row["close"] or "", "%d-%b-%Y")).days > 30:
                continue
        except ValueError:
            pass
        listed.append(row)
    listed.sort(key=lambda x: x["_ld"], reverse=True)
    for r in listed:
        r.pop("_ld", None)
    return {"open_upcoming": rows, "listed": listed[:60],
            "source": net.src("NSE IPOs (current, upcoming, past)", PAGE_IPO)}


def ipo_subscription(symbol):
    d = _get("/api/ipo-active-category?symbol=" + symbol.upper(), ttl=600)
    rows = []
    for r in (d.get("dataList") or [])[1:]:
        rows.append({"category": r.get("category"), "times": _num(r.get("noOfTotalMeant")),
                     "offered": _num(r.get("noOfShareOffered")), "bid": _num(r.get("noOfSharesBid"))})
    return {"rows": rows, "source": net.src("NSE IPO bid details", PAGE_IPO)}


# ------------------------------------------------------------------ index constituents (cap buckets)

INDEX_CSV = {
    "large": ("NIFTY 100", "https://niftyindices.com/IndexConstituent/ind_nifty100list.csv"),
    "mid": ("NIFTY MIDCAP 150", "https://niftyindices.com/IndexConstituent/ind_niftymidcap150list.csv"),
    "small": ("NIFTY SMALLCAP 250", "https://niftyindices.com/IndexConstituent/ind_niftysmallcap250list.csv"),
}


def constituents(bucket):
    name, url = INDEX_CSV[bucket]
    text = net.fetch(url, ttl=86400)
    return parse_constituents(text, name, url)


def parse_constituents(text, name, url):
    rows = []
    for r in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        sym = (r.get("Symbol") or "").strip().upper()
        if SYMBOL_RE.match(sym):
            rows.append({"symbol": sym, "name": (r.get("Company Name") or "").strip(),
                         "industry": (r.get("Industry") or "").strip(), "isin": (r.get("ISIN Code") or "").strip()})
    return {"index": name, "rows": rows, "source": net.src("%s constituents (NSE Indices)" % name, url)}
