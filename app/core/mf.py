# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""Mutual funds: NAV history from mfapi.in (which republishes AMFI's daily NAVs),
with returns, CAGR, worst fall and a simple keep/review signal."""
import re
from datetime import datetime, timedelta

from . import net

API = "https://api.mfapi.in/mf"
AMFI = "https://www.amfiindia.com/net-asset-value"


def search(q):
    q = re.sub(r"[^\w &\-]", " ", q)[:80].strip()
    return net.fetch_json(API + "/search?q=" + q.replace(" ", "%20"), ttl=86400)[:25]


def history(code):
    d = net.fetch_json("%s/%d" % (API, int(code)), ttl=6 * 3600)
    if d.get("status") != "SUCCESS" or not d.get("data"):
        raise net.FetchError("No NAV history for scheme %s" % code)
    return d


def analyse(d, benchmark=None):
    meta = d["meta"]
    pts = []
    for r in d["data"]:
        try:
            pts.append((datetime.strptime(r["date"], "%d-%m-%Y"), float(r["nav"])))
        except (KeyError, ValueError):
            continue
    pts.sort()
    if len(pts) < 2:
        raise net.FetchError("Not enough NAV points.")
    last_d, last = pts[-1]

    def at(days):
        target = last_d - timedelta(days=days)
        older = [p for p in pts if p[0] <= target]
        return older[-1] if older else None

    rets = {}
    for label, days in (("1m", 30), ("3m", 91), ("6m", 182), ("1y", 365), ("3y", 1095), ("5y", 1826), ("10y", 3652)):
        p = at(days)
        if not p:
            rets[label] = None
            continue
        yrs = days / 365.25
        tot = last / p[1] - 1
        rets[label] = round(((1 + tot) ** (1 / yrs) - 1) * 100 if yrs >= 1 else tot * 100, 2)
    peak, mdd, mdd_at = pts[0][1], 0.0, None
    for dt, v in pts:
        peak = max(peak, v)
        dd = v / peak - 1
        if dd < mdd:
            mdd, mdd_at = dd, dt
    # rolling 1-year returns: how often did a 1-year holding lose money?
    roll = []
    j = 0
    for i in range(len(pts)):
        while j < i and (pts[i][0] - pts[j][0]).days > 365:
            j += 1
        if j and (pts[i][0] - pts[j - 1][0]).days >= 365:
            roll.append(pts[i][1] / pts[j - 1][1] - 1)
    neg = round(sum(1 for r in roll if r < 0) / len(roll) * 100, 1) if roll else None
    sig, why = "Hold", []
    cat = meta.get("scheme_category") or ""
    if rets.get("3y") is not None and rets.get("3y") < 8 and "Equity" in cat:
        sig = "Review"
        why.append("3-year CAGR %.1f%% is under 8%% for an equity fund" % rets["3y"])
    if rets.get("1y") is not None and rets["1y"] < -10:
        sig = "Review"
        why.append("Down %.1f%% over 1 year" % abs(rets["1y"]))
    if not why:
        why.append("No review rule triggered (3y CAGR >= 8%, 1y > -10%)")
    plan = "Direct" if "direct" in (meta.get("scheme_name") or "").lower() else "Regular"
    if plan == "Regular":
        why.append("Regular plan: the Direct plan of the same fund usually costs ~0.5-1.5% a year less")
    return {"code": meta.get("scheme_code"), "name": meta.get("scheme_name"), "house": meta.get("fund_house"),
            "category": cat, "plan": plan, "nav": last, "nav_date": last_d.strftime("%Y-%m-%d"),
            "returns": rets, "max_drawdown_pct": round(mdd * 100, 1),
            "max_drawdown_date": mdd_at.strftime("%Y-%m-%d") if mdd_at else None,
            "pct_1y_windows_negative": neg, "since": pts[0][0].strftime("%Y-%m-%d"),
            "signal": sig, "why": why,
            "series": [[p[0].strftime("%Y-%m-%d"), p[1]] for p in pts[-1300::5]],
            "source": net.src("AMFI NAV via mfapi.in", "%s/%s" % (API, meta.get("scheme_code")),
                              note="Cross-check on %s" % AMFI)}
