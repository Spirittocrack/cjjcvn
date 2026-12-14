# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""The live list of every stock on NSE and BSE.

Sources (all public, no login):
  - Zerodha Kite's daily instrument dumps  https://api.kite.trade/instruments/NSE  and  /BSE
    (the same master list Kite and the Kite MCP server use; has the BSE scrip code)
  - NSE's own equity lists (EQUITY_L.csv mainboard, SME_EQUITY_L.csv Emerge) for ISIN, series
    and listing date.

A company listed on both exchanges is one record with both listings. Some stocks
trade only on BSE (thousands of small companies), some only on NSE; each record
says where it trades so the rest of the dashboard asks the right exchange.

Matching NSE and BSE listings: by trading symbol first, then by company name
(Kite's BSE dump has no ISIN), so the "both / NSE only / BSE only" counts are
close, not exact to the last stock.
"""
import csv
import io
import json
import re
import threading
import time
from pathlib import Path

from . import net

KITE_DUMP = "https://api.kite.trade/instruments/%s"
NSE_EQ = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"
NSE_SME = "https://nsearchives.nseindia.com/emerge/corporates/content/SME_EQUITY_L.csv"
PAGE_KITE = "https://kite.trade/docs/connect/v3/market-quotes/#instruments"
PAGE_NSE_LIST = "https://www.nseindia.com/market-data/securities-available-for-trading"

CACHE_DIR = None          # set by server: trader/cache (stays out of git)
_lock = threading.Lock()
_U = {}                   # loaded universe

NSE_EQ_SUFFIX = {"BE", "BZ", "SM", "ST"}           # trade-for-trade / SME series on Kite: SYMBOL-BE etc.
ETF_RX = re.compile(r"\b(ETF|BEES|EXCHANGE TRADED|INDEX FUND|MUTUAL FUND|LIQUID|GILT|REIT|INVIT|FMP)\b|ETF$")
KEY_RX = re.compile(r"^(?:(NSE|BSE):)?([A-Z0-9][A-Z0-9&\-]{0,19})$")


def _norm_name(n):
    n = re.sub(r"[^A-Z0-9 ]", " ", (n or "").upper())
    n = re.sub(r"\b(LIMITED|LTD|L|THE|CO|COMPANY|CORPORATION|CORP|INDIA|IND)\b", " ", n)
    return re.sub(r"\s+", "", n)[:16]


def parse_kite_dump(text, exchange):
    """Kite instruments CSV -> list of equity listings on that exchange."""
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        if r.get("instrument_type") != "EQ" or r.get("segment") != exchange:
            continue
        ts = (r.get("tradingsymbol") or "").strip().upper()
        name = (r.get("name") or "").strip()
        if exchange == "NSE":
            base, _, suf = ts.rpartition("-")
            if base and suf in NSE_EQ_SUFFIX:
                sym, series = base, suf
            elif "-" in ts:
                continue                           # bonds, G-secs, T-bills (-N1, -SG, -GB...)
            else:
                sym, series = ts, "EQ"
        else:
            code = r.get("exchange_token") or ""
            if not code.startswith("5") or not name:   # 5xxxxx = BSE equity scrip codes; 7/8/9 = debt, CPs
                continue
            sym, series = ts, None
        if not KEY_RX.match(sym):
            continue
        out.append({"symbol": sym, "kite_ts": ts, "name": name, "series": series,
                    "token": int(r.get("instrument_token") or 0), "code": r.get("exchange_token"),
                    "tick": float(r.get("tick_size") or 0.05) or 0.05,
                    "etf": bool(ETF_RX.search(name.upper()))})
    return out


def parse_nse_list(text):
    """NSE EQUITY_L / SME_EQUITY_L csv -> {symbol: {name, isin, series, listed}}."""
    out = {}
    rd = csv.reader(io.StringIO(text.lstrip("﻿")))
    head = [h.strip().upper().replace(" ", "_") for h in next(rd, [])]
    ix = {h: i for i, h in enumerate(head)}
    for row in rd:
        if not row or len(row) < 3:
            continue
        g = lambda k: row[ix[k]].strip() if k in ix and ix[k] < len(row) else ""
        s = g("SYMBOL").upper()
        if KEY_RX.match(s):
            out[s] = {"name": g("NAME_OF_COMPANY"), "isin": g("ISIN_NUMBER"), "series": g("SERIES"),
                      "listed": g("DATE_OF_LISTING")}
    return out


def build(nse_rows, bse_rows, nse_lists=None):
    """Merge NSE and BSE listings into one record per company, keyed by an app symbol:
    the NSE symbol, else the BSE symbol, else 'BSE:<symbol>' when that BSE symbol belongs
    to a different company than the NSE symbol of the same spelling."""
    nse_lists = nse_lists or {}
    recs = {}
    by_name = {}
    for r in nse_rows:
        info = nse_lists.get(r["symbol"]) or {}
        rec = {"key": r["symbol"], "symbol": r["symbol"], "name": info.get("name") or r["name"],
               "nse": r["kite_ts"], "nse_token": r["token"], "series": info.get("series") or r["series"],
               "isin": info.get("isin") or None, "listed": info.get("listed") or None,
               "bse": None, "bse_code": None, "bse_token": None, "etf": r["etf"], "tick": r["tick"]}
        recs[r["symbol"]] = rec
        by_name.setdefault(_norm_name(rec["name"]), rec)
        by_name.setdefault(_norm_name(r["name"]), rec)
    for r in bse_rows:
        nk = _norm_name(r["name"])
        same_sym = recs.get(r["symbol"])
        target = None
        if same_sym and same_sym["bse"] is None:
            a, b = _norm_name(same_sym["name"]), nk
            if a[:6] == b[:6] or a.startswith(b[:8]) or b.startswith(a[:8]) or by_name.get(nk) is same_sym:
                target = same_sym
        if target is None and nk and len(nk) >= 6:
            cand = by_name.get(nk)
            if cand is not None and cand["bse"] is None:
                target = cand
        if target is not None:
            target.update({"bse": r["kite_ts"], "bse_code": r["code"], "bse_token": r["token"]})
            continue
        key = r["symbol"] if r["symbol"] not in recs else "BSE:" + r["symbol"]
        if key in recs:
            continue
        recs[key] = {"key": key, "symbol": r["symbol"], "name": r["name"], "nse": None, "nse_token": None,
                     "series": None, "isin": None, "listed": None, "bse": r["kite_ts"], "bse_code": r["code"],
                     "bse_token": r["token"], "etf": r["etf"], "tick": r["tick"]}
    by_code = {r["bse_code"]: r for r in recs.values() if r["bse_code"]}
    return {"recs": recs, "by_code": by_code}


def _cache_file():
    return Path(CACHE_DIR) / "universe.json" if CACHE_DIR else None


def load(force=False):
    """The merged NSE + BSE list, refreshed once a day (cached on disk for fast starts)."""
    with _lock:
        today = net.now_ist().strftime("%Y-%m-%d")
        if _U.get("day") == today and not force:
            return _U
        cf = _cache_file()
        if cf and cf.exists() and not force:
            try:
                d = json.loads(cf.read_text(encoding="utf-8"))
                if d.get("day") == today and d.get("recs"):
                    _set(d)
                    return _U
            except (OSError, ValueError):
                pass
        errs = []
        nse_rows = bse_rows = []
        try:
            nse_rows = parse_kite_dump(net.fetch(KITE_DUMP % "NSE", ttl=86400, timeout=40), "NSE")
        except net.FetchError as e:
            errs.append("Kite NSE list: %s" % e)
        try:
            bse_rows = parse_kite_dump(net.fetch(KITE_DUMP % "BSE", ttl=86400, timeout=40), "BSE")
        except net.FetchError as e:
            errs.append("Kite BSE list: %s" % e)
        lists = {}
        for url in (NSE_EQ, NSE_SME):
            try:
                lists.update(parse_nse_list(net.fetch(url, ttl=86400, timeout=30)))
            except net.FetchError as e:
                errs.append("NSE list: %s" % e)
        if not nse_rows and not bse_rows:
            if _U.get("recs"):
                return _U                             # keep yesterday's list rather than nothing
            raise net.FetchError("Could not load the NSE/BSE stock lists (%s)" % "; ".join(errs))
        b = build(nse_rows, bse_rows, lists)
        d = {"day": today, "recs": b["recs"], "errors": errs,
             "fetched_at": net.now_ist().strftime("%Y-%m-%d %H:%M IST")}
        _set(d)
        if cf:
            try:
                cf.parent.mkdir(parents=True, exist_ok=True)
                cf.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
        return _U


def _set(d):
    _U.clear()
    _U.update(d)
    _U["by_code"] = {r["bse_code"]: r for r in d["recs"].values() if r.get("bse_code")}
    _U["by_isin"] = {r["isin"]: r for r in d["recs"].values() if r.get("isin")}


def loaded():
    return bool(_U.get("recs"))


def lookup(text):
    """'RELIANCE', 'NSE:RELIANCE', 'BSE:AMBALALSA', '500325' or an ISIN -> record or None."""
    t = str(text or "").strip().upper()
    U = load()
    recs = U["recs"]
    if re.match(r"^IN[A-Z0-9]{10}$", t):
        return U["by_isin"].get(t)
    m = KEY_RX.match(t)
    if not m:
        return None
    ex, s = m.group(1), m.group(2)
    if ex == "BSE":
        r = recs.get("BSE:" + s) or recs.get(s)
        if r and r.get("bse") == s:
            return r
        return next((x for x in recs.values() if x.get("bse") == s), None)
    if ex is None and re.match(r"^\d{6}$", s):
        return U["by_code"].get(s)
    r = recs.get(s)
    if ex == "NSE" and r and not r.get("nse"):
        return None
    return r


def search(q, limit=20):
    """Symbol / company-name search over both exchanges, best matches first."""
    q = str(q or "").strip().upper()
    if not q:
        return []
    U = load()
    words = [w for w in re.split(r"[^A-Z0-9&]+", q) if w]
    hits = []
    for r in U["recs"].values():
        s, n = r["symbol"], (r["name"] or "").upper()
        if s == q or r.get("bse_code") == q or r.get("isin") == q:
            score = 0
        elif s.startswith(q):
            score = 1 + len(s) / 100
        elif n.startswith(q):
            score = 2 + len(n) / 1000
        elif words and all(w in n or w in s for w in words):
            score = 3 + len(n) / 1000
        else:
            continue
        score += 0.5 if r.get("etf") else 0
        score += 0 if r.get("nse") and r.get("bse") else 0.2
        hits.append((score, r))
    hits.sort(key=lambda x: x[0])
    return [card(r) for _, r in hits[:limit]]


def card(r):
    ex = [x for x, k in (("NSE", "nse"), ("BSE", "bse")) if r.get(k)]
    return {"key": r["key"], "symbol": r["symbol"], "name": r["name"], "exchanges": ex,
            "bse_code": r.get("bse_code"), "isin": r.get("isin"), "series": r.get("series"),
            "etf": r.get("etf"), "listed": r.get("listed")}


def stats():
    U = load()
    R = list(U["recs"].values())
    stocks = [r for r in R if not r.get("etf")]
    return {"nse": sum(1 for r in stocks if r["nse"]), "bse": sum(1 for r in stocks if r["bse"]),
            "both": sum(1 for r in stocks if r["nse"] and r["bse"]),
            "nse_only": sum(1 for r in stocks if r["nse"] and not r["bse"]),
            "bse_only": sum(1 for r in stocks if r["bse"] and not r["nse"]),
            "etfs": len(R) - len(stocks), "fetched_at": U.get("fetched_at"), "errors": U.get("errors") or [],
            "sources": [net.src("Zerodha Kite instrument list (NSE + BSE)", PAGE_KITE),
                        net.src("NSE securities available for trading", PAGE_NSE_LIST)]}


def listing(where="all", q="", offset=0, limit=50, etfs=False):
    U = load()
    R = [r for r in U["recs"].values() if etfs or not r.get("etf")]
    if where == "both":
        R = [r for r in R if r["nse"] and r["bse"]]
    elif where == "nse_only":
        R = [r for r in R if r["nse"] and not r["bse"]]
    elif where == "bse_only":
        R = [r for r in R if r["bse"] and not r["nse"]]
    if q:
        Q = q.strip().upper()
        R = [r for r in R if Q in r["symbol"] or Q in (r["name"] or "").upper() or Q == r.get("bse_code")]
    R.sort(key=lambda r: r["symbol"])
    return {"total": len(R), "rows": [card(r) for r in R[offset:offset + limit]], "offset": offset}
