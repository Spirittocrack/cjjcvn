"""Fundamentals from Screener.in public company pages (no login needed).

Parses the top ratios, quarterly results, growth tables, shareholding
(promoter / FII / DII / public) and the cons/pros box. Every number links back
to the page it came from.
"""
import html as _html
import re

from . import net

BASE = "https://www.screener.in"


def page_url(symbol, consolidated=True):
    return "%s/company/%s/%s" % (BASE, symbol.upper(), "consolidated/" if consolidated else "")


def _clean(s):
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _n(s):
    s = (s or "").replace("₹", "").replace(",", "").replace("%", "").replace("Cr.", "").strip()
    s = s.replace("+", "")
    try:
        return float(s)
    except ValueError:
        return None


def _table(html, section_id):
    i = html.find('id="%s"' % section_id)
    if i < 0:
        return []
    j = html.find("</table>", i)
    seg = html[i:j]
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", seg, re.S):
        cells = [_clean(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S)]
        if cells:
            out.append(cells)
    return out


def fetch_company(symbol):
    s = symbol.upper()
    url = page_url(s, True)
    try:
        html = net.fetch(url, ttl=6 * 3600, headers={"Accept": "text/html"})
    except net.FetchError:
        url = page_url(s, False)
        html = net.fetch(url, ttl=6 * 3600, headers={"Accept": "text/html"})
    d = parse_company(html, s)
    # A consolidated page with no quarterly numbers: fall back to standalone.
    if not d["quarters"] and url.endswith("consolidated/"):
        url2 = page_url(s, False)
        try:
            d2 = parse_company(net.fetch(url2, ttl=6 * 3600), s)
            if d2["quarters"]:
                d, url = d2, url2
        except net.FetchError:
            pass
    d["source"] = net.src("Screener.in", url)
    return d


def parse_company(html, symbol):
    name = None
    m = re.search(r"<h1[^>]*>(.*?)</h1>", html, re.S)
    if m:
        name = _clean(m.group(1))
    ratios = {}
    i = html.find('id="top-ratios"')
    if i >= 0:
        seg = html[i:html.find("</ul>", i)]
        for li in re.findall(r"<li[^>]*>(.*?)</li>", seg, re.S):
            nm = re.search(r'<span class="name">(.*?)</span>', li, re.S)
            vals = re.findall(r'<span class="number">(.*?)</span>', li, re.S)
            if nm:
                ratios[_clean(nm.group(1))] = [_n(_clean(v)) for v in vals]
    first = lambda k: (ratios.get(k) or [None])[0]
    hl = ratios.get("High / Low") or [None, None]

    q = _table(html, "quarters")
    quarters = []
    if q:
        heads = q[0][1:]
        rows = {r[0].replace(" +", "").strip(): r[1:] for r in q[1:]}
        sales = rows.get("Sales") or rows.get("Revenue") or []
        np_ = rows.get("Net Profit") or []
        eps = rows.get("EPS in Rs") or []
        opm = rows.get("OPM %") or rows.get("Financing Margin %") or []
        for k, h in enumerate(heads):
            quarters.append({"quarter": h, "sales_cr": _n(sales[k]) if k < len(sales) else None,
                             "net_profit_cr": _n(np_[k]) if k < len(np_) else None,
                             "eps": _n(eps[k]) if k < len(eps) else None,
                             "opm_pct": _n(opm[k]) if k < len(opm) else None})
        for k, r in enumerate(quarters):     # year-on-year: same quarter 4 columns earlier
            if k >= 4:
                for f in ("sales_cr", "net_profit_cr"):
                    a, b = r[f], quarters[k - 4][f]
                    r[f.replace("_cr", "_yoy_pct")] = round((a - b) / abs(b) * 100, 1) if a is not None and b else None

    growth = {}
    for m in re.finditer(r'<table class="ranges-table">(.*?)</table>', html, re.S):
        cells = [_clean(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", m.group(1), re.S)]
        if not cells:
            continue
        title, rest = cells[0], cells[1:]
        growth[title] = {rest[k].rstrip(":"): _n(rest[k + 1]) for k in range(0, len(rest) - 1, 2)}

    shp = _table(html, "shareholding")
    holding = []
    if shp:
        heads = shp[0][1:]
        rows = {r[0].replace(" +", "").strip(): r[1:] for r in shp[1:]}
        for k, h in enumerate(heads):
            g = lambda key: _n(rows.get(key, [None] * len(heads))[k]) if k < len(rows.get(key, [])) else None
            holding.append({"quarter": h, "promoters": g("Promoters"), "fii": g("FIIs"), "dii": g("DIIs"),
                            "government": g("Government"), "public": g("Public"),
                            "shareholders": g("No. of Shareholders")})

    def bullets(cls):
        i = html.find('class="%s"' % cls)
        if i < 0:
            return []
        j = html.find("</ul>", i)
        return [_clean(x) for x in re.findall(r"<li[^>]*>(.*?)</li>", html[i:j], re.S)][:8]

    bs = _table(html, "balance-sheet")
    debt = equity = None
    if bs:
        rows = {r[0].replace(" +", "").strip(): r[1:] for r in bs[1:]}
        b = rows.get("Borrowings") or []
        ec = rows.get("Equity Capital") or []
        rs = rows.get("Reserves") or []
        if b and ec and rs:
            debt, equity = _n(b[-1]), (_n(ec[-1]) or 0) + (_n(rs[-1]) or 0)
    links = re.findall(r'href="(https://www\.(?:nseindia|bseindia)\.com/[^"]+)"', html)
    annual = parse_annual(html)
    price = first("Current Price")
    bv = first("Book Value")
    wid = re.search(r'data-warehouse-id="(\d+)"', html)
    cid = re.search(r'data-company-id="(\d+)"', html)
    bse_code = re.search(r"bseindia\.com/[^\"]*?/(\d{6})/", html)
    return {
        "warehouse_id": wid.group(1) if wid else None, "company_id": cid.group(1) if cid else None,
        "bse_code": bse_code.group(1) if bse_code else None,
        "annual": annual, "derived": derive(annual, quarters, price, bv, first("Market Cap")),
        "pb": round(price / bv, 2) if price and bv else None,
        "symbol": symbol, "name": name,
        "market_cap_cr": first("Market Cap"), "price": first("Current Price"),
        "high_52w": hl[0] if hl else None, "low_52w": hl[1] if len(hl) > 1 else None,
        "pe": first("Stock P/E"), "book_value": first("Book Value"), "dividend_yield": first("Dividend Yield"),
        "roce": first("ROCE"), "roe": first("ROE"), "face_value": first("Face Value"),
        "debt_to_equity": round(debt / equity, 2) if debt is not None and equity else None,
        "quarters": quarters[-8:], "growth": growth, "shareholding": holding[-8:],
        "pros": bullets("pros"), "cons": bullets("cons"),
        "exchange_links": list(dict.fromkeys(links))[:3],
    }


def search(q):
    import urllib.parse
    d = net.fetch_json(BASE + "/api/company/search/?q=" + urllib.parse.quote(re.sub(r"[^\w &.\-]", "", q)[:60]), ttl=3600)
    out = []
    for r in d or []:
        m = re.match(r"^/company/([A-Z0-9&\-]+)/", r.get("url") or "")
        if m:
            out.append({"symbol": m.group(1), "name": r.get("name")})
    return out


def _yr_table(html, sec):
    t = _table(html, sec)
    if not t:
        return [], {}
    heads = t[0][1:]
    rows = {}
    for r in t[1:]:
        k = re.sub(r"\s*\+$", "", r[0]).strip()
        k = k.split("  ")[0]
        rows[k] = [_n(x) for x in r[1:]]
    return heads, rows


def parse_annual(html):
    """Ten-plus years of annual numbers: P&L, balance sheet, cash flow, efficiency ratios."""
    yh, pl = _yr_table(html, "profit-loss")
    bh, bs = _yr_table(html, "balance-sheet")
    ch, cf = _yr_table(html, "cash-flow")
    rh, ra = _yr_table(html, "ratios")
    years = [h for h in yh if h != "TTM"]

    def col(heads, rows, key, yr):
        v = rows.get(key) or []
        return v[heads.index(yr)] if yr in heads and heads.index(yr) < len(v) else None
    out = []
    for y in years:
        sales = col(yh, pl, "Sales", y) if "Sales" in pl else col(yh, pl, "Revenue", y)
        eq = (col(bh, bs, "Equity Capital", y) or 0) + (col(bh, bs, "Reserves", y) or 0)
        op = col(yh, pl, "Operating Profit", y) if "Operating Profit" in pl else col(yh, pl, "Financing Profit", y)
        intr = col(yh, pl, "Interest", y)
        out.append({"year": y, "sales": sales, "op_profit": op, "opm": col(yh, pl, "OPM %", y),
                    "interest": intr, "pbt": col(yh, pl, "Profit before tax", y),
                    "net_profit": col(yh, pl, "Net Profit", y), "eps": col(yh, pl, "EPS in Rs", y),
                    "payout": col(yh, pl, "Dividend Payout %", y),
                    "equity": eq or None, "borrowings": col(bh, bs, "Borrowings", y),
                    "total_assets": col(bh, bs, "Total Assets", y),
                    "cfo": col(ch, cf, "Cash from Operating Activity", y), "fcf": col(ch, cf, "Free Cash Flow", y),
                    "roce": col(rh, ra, "ROCE %", y), "debtor_days": col(rh, ra, "Debtor Days", y),
                    "wc_days": col(rh, ra, "Working Capital Days", y)})
    ttm = None
    if "TTM" in yh:
        ttm = {"sales": col(yh, pl, "Sales", "TTM") or col(yh, pl, "Revenue", "TTM"),
               "net_profit": col(yh, pl, "Net Profit", "TTM"), "eps": col(yh, pl, "EPS in Rs", "TTM")}
    return {"years": out[-12:], "ttm": ttm}


def _cagr(a, b, n):
    return round(((b / a) ** (1 / n) - 1) * 100, 1) if a and b and a > 0 and b > 0 and n > 0 else None


def derive(annual, quarters, price, bv, mcap):
    """Ratios a long-term investor checks, computed from the annual tables above."""
    Y = [y for y in annual.get("years") or [] if y.get("sales") is not None]
    ttm = annual.get("ttm") or {}
    d = {}
    if not Y:
        return d
    last = Y[-1]
    eps = ttm.get("eps") if ttm.get("eps") is not None else last.get("eps")
    d["eps_ttm"] = eps
    d["pe_calc"] = round(price / eps, 1) if price and eps and eps > 0 else None
    d["earnings_yield"] = round(eps / price * 100, 2) if price and eps else None
    d["pb"] = round(price / bv, 2) if price and bv else None
    if last.get("op_profit") is not None and last.get("interest"):
        d["interest_cover"] = round(last["op_profit"] / last["interest"], 1)
    if last.get("borrowings") is not None and last.get("equity"):
        d["debt_to_equity"] = round(last["borrowings"] / last["equity"], 2)
    if last.get("net_profit") and last.get("equity"):
        d["roe_last"] = round(last["net_profit"] / last["equity"] * 100, 1)
    for n in (3, 5, 10):
        if len(Y) > n:
            d["sales_cagr_%dy" % n] = _cagr(Y[-1 - n]["sales"], last["sales"], n)
            d["profit_cagr_%dy" % n] = _cagr(Y[-1 - n].get("net_profit"), last.get("net_profit"), n)
            d["eps_cagr_%dy" % n] = _cagr(Y[-1 - n].get("eps"), last.get("eps"), n)
    if d.get("pe_calc") and d.get("eps_cagr_5y") and d["eps_cagr_5y"] > 0:
        d["peg"] = round(d["pe_calc"] / d["eps_cagr_5y"], 2)
    f5 = [y.get("fcf") for y in Y[-5:] if y.get("fcf") is not None]
    if f5:
        d["fcf_5y_cr"] = round(sum(f5))
        d["fcf_positive_years"] = "%d of %d" % (sum(1 for x in f5 if x > 0), len(f5))
        if mcap:
            d["fcf_yield"] = round(sum(f5) / len(f5) / mcap * 100, 2)
    c5 = [(y.get("cfo"), y.get("net_profit")) for y in Y[-5:] if y.get("cfo") is not None and y.get("net_profit")]
    if c5 and sum(b for a, b in c5) > 0:
        d["cash_conversion"] = round(sum(a for a, b in c5) / sum(b for a, b in c5), 2)
    loss_years = [y["year"] for y in Y[-10:] if (y.get("net_profit") or 0) < 0]
    d["loss_years_10y"] = len(loss_years)
    if last.get("payout") is not None:
        d["payout"] = last["payout"]
    # Piotroski-style quality checks (the subset Screener's tables allow), each a yes/no fact
    if len(Y) >= 2:
        a, b = Y[-2], Y[-1]
        chk = []
        def add(name, ok):
            if ok is not None:
                chk.append({"check": name, "ok": bool(ok)})
        add("Profitable last year", (b.get("net_profit") or 0) > 0)
        add("Operating cash flow positive", None if b.get("cfo") is None else b["cfo"] > 0)
        add("Cash flow above profit (earnings are real)", None if b.get("cfo") is None or b.get("net_profit") is None else b["cfo"] > b["net_profit"])
        roa = lambda y: y["net_profit"] / y["total_assets"] if y.get("net_profit") is not None and y.get("total_assets") else None
        add("Return on assets improved", None if roa(a) is None or roa(b) is None else roa(b) > roa(a))
        lev = lambda y: y["borrowings"] / y["total_assets"] if y.get("borrowings") is not None and y.get("total_assets") else None
        add("Debt fell vs assets", None if lev(a) is None or lev(b) is None else lev(b) <= lev(a))
        add("Operating margin improved", None if a.get("opm") is None or b.get("opm") is None else b["opm"] >= a["opm"])
        at = lambda y: y["sales"] / y["total_assets"] if y.get("sales") and y.get("total_assets") else None
        add("Asset turnover improved", None if at(a) is None or at(b) is None else at(b) >= at(a))
        d["quality_checks"] = chk
        d["quality_score"] = "%d / %d" % (sum(1 for c in chk if c["ok"]), len(chk)) if chk else None
    return d


def peers(warehouse_id):
    """Screener's peer comparison table for the company's industry."""
    html = net.fetch("%s/api/company/%s/peers/" % (BASE, warehouse_id), ttl=6 * 3600)
    return parse_peers(html)


def parse_peers(html):
    rows = []
    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S)
    if not trs:
        return rows
    head = [_clean(c) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", trs[0], re.S)]
    keymap = {"CMP": "price", "P/E": "pe", "Mar Cap": "mcap_cr", "Div Yld": "div_yield", "Qtr Profit Var": "qtr_profit_var",
              "Qtr Sales Var": "qtr_sales_var", "ROCE": "roce", "NP Qtr": "np_qtr_cr", "Sales Qtr": "sales_qtr_cr"}
    for tr in trs[1:]:
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(tds) < 3:
            continue
        link = re.search(r'href="/company/([^/"]+)/', tr)
        row = {"name": _clean(tds[1]), "symbol": link.group(1) if link else None}
        for h, v in zip(head[2:], tds[2:]):
            for k, f in keymap.items():
                if h.startswith(k):
                    row[f] = _n(_clean(v))
        if row["name"] and not row["name"].lower().startswith(("median", "total")):
            rows.append(row)
    return rows[:12]


def pe_history(company_id, days=1825):
    """Daily P/E and the 5-year median P/E from Screener's chart data."""
    d = net.fetch_json("%s/api/company/%s/chart/?q=Price+to+Earning-Median+PE-EPS&days=%d&consolidated=true" % (
        BASE, company_id, days), ttl=6 * 3600)
    out = {}
    for ds in d.get("datasets") or []:
        vals = [(v[0], _n(str(v[1]))) for v in ds.get("values") or [] if v and len(v) > 1]
        out[ds.get("metric")] = [v for v in vals if v[1] is not None]
    pe = out.get("Price to Earning") or []
    med = out.get("Median PE") or []
    return {"pe": pe[-400:], "median_pe": med[-1][1] if med else None, "eps": out.get("EPS") or []}
