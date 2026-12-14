# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Indicators, transparent rule-based scores and simulations.

Nothing here invents data: every rule reads a number fetched from a named
source and writes the evidence (value, threshold, source) next to the result.
These are screening rules, not advice.
"""
import math
import random
import statistics as st


# ------------------------------------------------------------------ indicators

def sma(vals, n):
    return sum(vals[-n:]) / n if len(vals) >= n else None


def rsi(closes, n=14):
    if len(closes) <= n:
        return None
    gains = losses = 0.0
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]
        gains += max(d, 0)
        losses += max(-d, 0)
    ag, al = gains / n, losses / n
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        ag = (ag * (n - 1) + max(d, 0)) / n
        al = (al * (n - 1) + max(-d, 0)) / n
    if al == 0:
        return 100.0
    return round(100 - 100 / (1 + ag / al), 1)


def atr(bars, n=14):
    if len(bars) <= n:
        return None
    trs = []
    for i in range(1, len(bars)):
        h, l, pc = bars[i]["h"], bars[i]["l"], bars[i - 1]["c"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    a = sum(trs[:n]) / n
    for t in trs[n:]:
        a = (a * (n - 1) + t) / n
    return a


def pct(a, b):
    return (a - b) / b * 100 if a is not None and b else None


def ema_series(vals, n):
    k, e, out = 2 / (n + 1), None, []
    for v in vals:
        e = v if e is None else v * k + e * (1 - k)
        out.append(e)
    return out


def macd(closes, fast=12, slow=26, sig=9):
    """MACD line, signal line and histogram; `cross` is set on the bar the lines crossed."""
    if len(closes) < slow + sig + 1:
        return None
    line = [a - b for a, b in zip(ema_series(closes, fast), ema_series(closes, slow))]
    sg = ema_series(line[slow - 1:], sig)
    h, h_prev = line[-1] - sg[-1], line[-2] - sg[-2]
    cross = "bullish" if h > 0 >= h_prev else "bearish" if h < 0 <= h_prev else None
    return {"macd": round(line[-1], 2), "signal": round(sg[-1], 2), "hist": round(h, 2), "above": h > 0,
            "cross": cross}


def bollinger(closes, n=20, k=2.0):
    if len(closes) < n:
        return None
    w = closes[-n:]
    m, sd = sum(w) / n, st.pstdev(w)
    up, lo = m + k * sd, m - k * sd
    return {"upper": up, "lower": lo, "mid": m, "pct_b": round((closes[-1] - lo) / (up - lo), 2) if up > lo else None}


def beta(bars, bench_bars, days=250):
    """Beta vs a benchmark over the last `days` common trading days (1.0 = moves with the market)."""
    bc = {b["d"]: b["c"] for b in bench_bars or []}
    pairs = [(b["c"], bc[b["d"]]) for b in bars if b["d"] in bc][-days - 1:]
    if len(pairs) < 60:
        return None
    rs = [pairs[i][0] / pairs[i - 1][0] - 1 for i in range(1, len(pairs))]
    rb = [pairs[i][1] / pairs[i - 1][1] - 1 for i in range(1, len(pairs))]
    ms, mb = sum(rs) / len(rs), sum(rb) / len(rb)
    var = sum((b - mb) ** 2 for b in rb)
    return round(sum((a - ms) * (b - mb) for a, b in zip(rs, rb)) / var, 2) if var else None


def technicals(bars):
    closes = [b["c"] for b in bars]
    if len(closes) < 20:
        return {}
    last = closes[-1]
    s20, s50, s200 = sma(closes, 20), sma(closes, 50), sma(closes, 200)
    yr = closes[-250:]
    hi, lo = max(yr), min(yr)
    close_only = all(b["h"] == b["l"] == b["c"] for b in bars[-20:])
    a = None if close_only else atr(bars[-60:])
    if a is None and len(closes) > 21:
        rets = [abs(closes[i] / closes[i - 1] - 1) for i in range(len(closes) - 20, len(closes))]
        a = last * sum(rets) / len(rets) * 1.25          # close-to-close proxy for ATR
    ret = lambda d: pct(last, closes[-d - 1]) if len(closes) > d else None
    vol20 = sum(b["v"] for b in bars[-20:]) / 20 if bars[-1]["v"] else None
    dr = [closes[i] / closes[i - 1] - 1 for i in range(max(1, len(closes) - 250), len(closes)) if closes[i - 1]]
    bb = bollinger(closes)
    return {
        "macd": macd(closes[-400:]), "boll_pct_b": bb["pct_b"] if bb else None,
        "boll_upper": bb["upper"] if bb else None, "boll_lower": bb["lower"] if bb else None,
        "volatility_1y": round(st.pstdev(dr) * math.sqrt(252) * 100, 1) if len(dr) > 20 else None,
        "vol_ratio": round(bars[-1]["v"] / vol20, 2) if vol20 else None,
        "pos_52w": round((last - lo) / (hi - lo) * 100) if hi > lo else None,
        "last": last, "as_of": bars[-1]["d"], "sma20": s20, "sma50": s50, "sma200": s200,
        "rsi14": rsi(closes[-200:]), "atr14": a, "high_52w": hi, "low_52w": lo,
        "from_high_pct": pct(last, hi), "from_low_pct": pct(last, lo),
        "ret_1w": ret(5), "ret_1m": ret(21), "ret_3m": ret(63), "ret_6m": ret(126), "ret_1y": ret(250),
        "above_50": last > s50 if s50 else None, "above_200": last > s200 if s200 else None,
        "golden": (s50 > s200) if s50 and s200 else None, "vol20": vol20,
        "breakout_20d": last >= max(closes[-21:-1]) if len(closes) > 21 else None,
        "atr_is_proxy": close_only,
    }


# ------------------------------------------------------------------ long-term score

def _rule(out, ok, pts, text, value, ref):
    out.append({"ok": ok, "points": pts if ok else (-pts if ok is False else 0), "text": text,
                "value": value, "ref": ref})


def long_term_score(f, q=None, tech=None):
    """f: screener.parse_company(...) dict; q: nse quote; tech: technicals().
    Returns score 0-100, a plain verdict and the list of rules with evidence."""
    R = []
    sref = (f.get("source") or {}).get("url")
    qref = ((q or {}).get("source") or {}).get("url")
    g = f.get("growth") or {}
    sales5 = (g.get("Compounded Sales Growth") or {}).get("5 Years")
    prof5 = (g.get("Compounded Profit Growth") or {}).get("5 Years")
    roe3 = (g.get("Return on Equity") or {}).get("3 Years")
    if f.get("roce") is not None:
        _rule(R, f["roce"] >= 15 if f["roce"] >= 15 or f["roce"] < 10 else None, 12,
              "ROCE %.1f%% (good is 15%% or more, weak under 10%%)" % f["roce"], f["roce"], sref)
    if roe3 is not None or f.get("roe") is not None:
        v = roe3 if roe3 is not None else f["roe"]
        _rule(R, v >= 15 if v >= 15 or v < 10 else None, 10,
              "ROE %.0f%% %s (good is 15%%+)" % (v, "over 3 years" if roe3 is not None else "latest"), v, sref)
    if sales5 is not None:
        _rule(R, sales5 >= 12 if sales5 >= 12 or sales5 < 5 else None, 10,
              "Sales grew %.0f%% a year over 5 years (good is 12%%+)" % sales5, sales5, sref)
    if prof5 is not None:
        _rule(R, prof5 >= 12 if prof5 >= 12 or prof5 < 5 else None, 12,
              "Profit grew %.0f%% a year over 5 years (good is 12%%+)" % prof5, prof5, sref)
    de = f.get("debt_to_equity")
    if de is not None:
        _rule(R, de <= 0.5 if de <= 0.5 or de > 1.5 else None, 10,
              "Debt is %.2fx equity (low is under 0.5, high over 1.5)" % de, de, sref)
    qs = [x for x in (f.get("quarters") or []) if x.get("net_profit_yoy_pct") is not None]
    if qs:
        y = qs[-1]["net_profit_yoy_pct"]
        _rule(R, y >= 10 if y >= 10 or y < -10 else None, 10,
              "Latest quarter (%s) profit %+.0f%% vs the same quarter last year" % (qs[-1]["quarter"], y), y, sref)
    pe, spe = (q or {}).get("pe") or f.get("pe"), (q or {}).get("sector_pe")
    if pe and spe:
        rel = pe / spe
        _rule(R, rel <= 0.9 if rel <= 0.9 or rel > 1.5 else None, 8,
              "P/E %.1f vs its sector %.1f (%.0f%% of sector)" % (pe, spe, rel * 100), round(rel, 2), qref)
    sh = f.get("shareholding") or []
    if len(sh) >= 4 and sh[-1].get("promoters") is not None and sh[-4].get("promoters") is not None:
        d = sh[-1]["promoters"] - sh[-4]["promoters"]
        _rule(R, d >= 0 if abs(d) >= 0.5 or d >= 0 else False, 6,
              "Promoter holding %.2f%% (%+.2f pts over 4 quarters)" % (sh[-1]["promoters"], d), d, sref)
    if len(sh) >= 4 and all(sh[k].get("fii") is not None and sh[k].get("dii") is not None for k in (-1, -4)):
        d = (sh[-1]["fii"] + sh[-1]["dii"]) - (sh[-4]["fii"] + sh[-4]["dii"])
        _rule(R, d > 0.5 if abs(d) > 0.5 else None, 6,
              "FII + DII own %.1f%% (%+.1f pts over 4 quarters)" % (sh[-1]["fii"] + sh[-1]["dii"], d), d, sref)
    dv = f.get("derived") or {}
    ic = dv.get("interest_cover")
    if ic is not None:
        _rule(R, ic >= 4 if ic >= 4 or ic < 1.5 else None, 6,
              "Interest cover %.1fx: operating profit vs interest (safe is 4x+, risky under 1.5x)" % ic, ic, sref)
    cc = dv.get("cash_conversion")
    if cc is not None:
        _rule(R, cc >= 0.8 if cc >= 0.8 or cc < 0.5 else None, 8,
              "Cash conversion %.2f: 5-year operating cash flow / net profit (good is 0.8+)" % cc, cc, sref)
    peg = dv.get("peg")
    if peg is not None:
        _rule(R, peg <= 1.2 if peg <= 1.2 or peg > 2.5 else None, 6,
              "PEG %.2f: P/E divided by 5-year EPS growth (cheap for its growth under 1.2, pricey over 2.5)" % peg,
              peg, sref)
    if tech and tech.get("above_200") is not None:
        _rule(R, tech["above_200"], 8, "Price %s its 200-day average (%.0f)" %
              ("above" if tech["above_200"] else "below", tech["sma200"]), tech["last"], None)
    max_pts = sum(abs(r["points"]) if r["points"] else _max_for(r) for r in R) or 1
    got = sum(r["points"] for r in R)
    score = round(50 + 50 * got / max_pts)
    score = max(0, min(100, score))
    if len(R) < 4:
        verdict = "Not enough data"
    elif score >= 70:
        verdict = "Strong candidate"
    elif score >= 55:
        verdict = "Worth a closer look"
    elif score >= 40:
        verdict = "Mixed"
    else:
        verdict = "Weak on these rules"
    return {"score": score, "verdict": verdict, "rules": R, "rules_checked": len(R)}


def _max_for(r):
    # neutral rules still count toward the maximum so the score isn't inflated
    return {"ROCE": 12, "ROE": 10, "Sales": 10, "Profit": 12, "Debt": 10, "Latest": 10, "P/E": 8,
            "Promoter": 6, "FII": 6, "Price": 8, "Interest": 6, "Cash": 8, "PEG": 6,
            "Valuation": 6}.get(r["text"].split()[0], 8)


def decision_summary(f, q, tech):
    """Five plain-language checks a long-term buyer asks, each with the numbers behind it.
    status: good / mixed / weak / unknown."""
    f, q, t = f or {}, q or {}, tech or {}
    dv = f.get("derived") or {}
    out = []

    def add(area, status, text):
        out.append({"area": area, "status": status, "text": text})
    pe, spe, mpe = q.get("pe") or f.get("pe"), q.get("sector_pe"), f.get("median_pe")
    if pe:
        bits = ["P/E %.1f" % pe]
        cheap = dear = 0
        if spe:
            bits.append("sector %.1f" % spe)
            cheap += pe < spe * 0.9
            dear += pe > spe * 1.5
        if mpe:
            bits.append("own 5-yr median %.1f" % mpe)
            cheap += pe < mpe * 0.9
            dear += pe > mpe * 1.3
        if dv.get("peg") is not None:
            bits.append("PEG %.2f" % dv["peg"])
        if f.get("pb") or dv.get("pb"):
            bits.append("P/B %.2f" % (f.get("pb") or dv.get("pb")))
        add("Valuation", "good" if cheap and not dear else "weak" if dear and not cheap else "mixed", ", ".join(bits))
    elif f:
        add("Valuation", "weak" if (dv.get("eps_ttm") or 0) <= 0 else "unknown", "No P/E: the company has no profit over the last 12 months" if (dv.get("eps_ttm") or 0) <= 0 else "P/E not available")
    roce, roe = f.get("roce"), f.get("roe")
    if roce is not None or roe is not None:
        good = (roce or 0) >= 15 and (roe or 0) >= 15
        weak = (roce if roce is not None else 99) < 10 or (roe if roe is not None else 99) < 10
        txt = "ROCE %s%%, ROE %s%%" % (roce if roce is not None else "—", roe if roe is not None else "—")
        if dv.get("quality_score"):
            txt += ", quality checks passed %s" % dv["quality_score"]
        add("Quality", "good" if good else "weak" if weak else "mixed", txt)
    s5, p5 = dv.get("sales_cagr_5y"), dv.get("profit_cagr_5y")
    if s5 is not None or p5 is not None:
        ok = (s5 or 0) >= 12 and (p5 or 0) >= 12
        bad = (s5 if s5 is not None else 99) < 5 or (p5 if p5 is not None else 99) < 0
        add("Growth", "good" if ok else "weak" if bad else "mixed",
            "Sales %s%% and profit %s%% a year over 5 years; EPS %s%%" % (
                s5 if s5 is not None else "—", p5 if p5 is not None else "—",
                dv.get("eps_cagr_5y") if dv.get("eps_cagr_5y") is not None else "—"))
    de, ic = f.get("debt_to_equity") if f.get("debt_to_equity") is not None else dv.get("debt_to_equity"), dv.get("interest_cover")
    if de is not None:
        ok = de <= 0.5 and (ic is None or ic >= 4)
        bad = de > 1.5 or (ic is not None and ic < 1.5)
        add("Financial health", "good" if ok else "weak" if bad else "mixed",
            "Debt/equity %.2f%s%s" % (de, ", interest cover %.1fx" % ic if ic is not None else "",
                                      ", 5-yr cash conversion %.2f" % dv["cash_conversion"] if dv.get("cash_conversion") is not None else ""))
    if t.get("last"):
        rsi_v, a200, m = t.get("rsi14"), t.get("above_200"), t.get("macd") or {}
        good = a200 and m.get("above") and (rsi_v or 50) < 70
        weak = a200 is False and not m.get("above")
        txt = "%s the 200-day average, RSI %s, MACD %s" % ("Above" if a200 else "Below" if a200 is False else "—",
                                                          rsi_v if rsi_v is not None else "—",
                                                          "above signal" if m.get("above") else "below signal" if m else "—")
        if rsi_v is not None and rsi_v >= 70:
            txt += " (overbought: wait for a pullback)"
        elif rsi_v is not None and rsi_v <= 30:
            txt += " (oversold)"
        add("Price trend", "good" if good else "weak" if weak else "mixed", txt)
    return out


# ------------------------------------------------------------------ holding signals

def holding_signal(h, tech, score=None, cfg=None):
    """h: {symbol, qty, avg, price, weight_pct}. Returns action + reasons (each reason
    is a measurable fact). Action is one of: Add on dips, Hold, Book partial profit,
    Review / consider exit, Trim (too big)."""
    cfg = cfg or {}
    reasons, action = [], "Hold"
    price, avg = h.get("price"), h.get("avg")
    gain = pct(price, avg)
    t = tech or {}
    max_w = cfg.get("max_position_pct", 20)
    if h.get("weight_pct") and h["weight_pct"] > max_w:
        action = "Trim (too big)"
        reasons.append("%.1f%% of your portfolio is more than your %g%% cap" % (h["weight_pct"], max_w))
    if t.get("rsi14") and t["rsi14"] >= 75 and gain and gain > 25:
        action = "Book partial profit" if action == "Hold" else action
        reasons.append("Up %.0f%% on your cost and RSI %.0f (overbought is 70+)" % (gain, t["rsi14"]))
    weak_fund = score is not None and score.get("score") is not None and score["score"] < 40 and score.get("rules_checked", 0) >= 4
    if t.get("above_200") is False and (weak_fund or (t.get("ret_6m") is not None and t["ret_6m"] < -20)):
        action = "Review / consider exit"
        reasons.append("Below its 200-day average (%.0f)" % t["sma200"])
        if weak_fund:
            reasons.append("Long-term rule score is only %d/100" % score["score"])
        if t.get("ret_6m") is not None and t["ret_6m"] < -20:
            reasons.append("Down %.0f%% in 6 months" % abs(t["ret_6m"]))
    strong = score is not None and score.get("score", 0) >= 65
    if action == "Hold" and strong and t.get("from_high_pct") is not None and t["from_high_pct"] <= -15:
        action = "Add on dips"
        reasons.append("Rule score %d/100 and %.0f%% below its 52-week high" % (score["score"], abs(t["from_high_pct"])))
    if action == "Hold":
        if t.get("above_200"):
            reasons.append("Trend intact: above the 200-day average")
        if strong:
            reasons.append("Rule score %d/100" % score["score"])
        if not reasons:
            reasons.append("No rule triggered")
    stop = None
    if price and t.get("atr14"):
        stop = round(max(price - 3 * t["atr14"], (t.get("sma200") or 0) * 0.97 if t.get("sma200") else 0), 2)
    return {"action": action, "reasons": reasons, "gain_pct": gain, "review_below": stop}


# ------------------------------------------------------------------ Indian trading costs (Zerodha-style)

def charges(side, qty, price, product="MIS"):
    """Approximate statutory + brokerage charges in rupees for one leg (NSE equity).
    Rates: brokerage 0.03% capped Rs 20 (intraday) / Rs 0 (delivery); STT 0.025% sell (intraday),
    0.1% both sides (delivery); exchange 0.00297%; SEBI 0.0001%; stamp 0.003% (MIS) / 0.015% (CNC) on buy;
    GST 18% on brokerage + exchange + SEBI. Source: zerodha.com/charges."""
    v = qty * price
    if product == "MIS":
        brk = min(20.0, v * 0.0003)
        stt = v * 0.00025 if side == "sell" else 0
        stamp = v * 0.00003 if side == "buy" else 0
    else:
        brk = 0.0
        stt = v * 0.001
        stamp = v * 0.00015 if side == "buy" else 0
    exch = v * 0.0000297
    sebi = v * 0.000001
    gst = 0.18 * (brk + exch + sebi)
    return round(brk + stt + stamp + exch + sebi + gst, 2)


# ------------------------------------------------------------------ day trading

def opening_range(bars_today, minutes=15):
    """bars_today: 5-minute bars of one session from 09:15. Returns OR high/low and the
    first bar that CLOSES above the OR high after the range is complete."""
    n = max(1, minutes // 5)
    if len(bars_today) < n:
        return None
    rng = bars_today[:n]
    hi, lo = max(b["h"] for b in rng), min(b["l"] for b in rng)
    trig = None
    for b in bars_today[n:]:
        if b["c"] > hi:
            trig = b
            break
    vol_or = sum(b["v"] for b in rng) / n
    return {"or_high": hi, "or_low": lo, "or_mid": (hi + lo) / 2, "or_end": rng[-1]["t"][11:16],
            "triggered": bool(trig), "trigger_time": trig["t"][11:16] if trig else None,
            "trigger_price": trig["c"] if trig else None, "last": bars_today[-1]["c"],
            "last_time": bars_today[-1]["t"][11:16], "or_avg_volume": vol_or}


def plan_trade(entry, stop, target_r=2.0, tick=0.05):
    if stop >= entry:
        raise ValueError("The stop must be below the entry for a long trade.")
    r = entry - stop
    target = round(round((entry + r * target_r) / tick) * tick, 2)
    return {"entry": round(entry, 2), "stop": round(math.floor(stop / tick) * tick, 2), "target": target,
            "risk_per_share": round(r, 2), "target_r": target_r}


def size_trade(plan, cfg, cash, product="MIS"):
    """Whole shares under max loss per trade, position cap, max order and cash buffer
    (MIS uses Zerodha's 5x intraday leverage only if allow_leverage)."""
    e, s = plan["entry"], plan["stop"]
    risk_ps = e - s
    lev = 5 if (product == "MIS" and cfg.get("allow_leverage")) else 1
    usable = max(0.0, cash * (1 - cfg.get("cash_buffer_pct", 10) / 100)) * lev
    limits = {
        "max loss per trade": math.floor(cfg["max_loss_per_trade"] / risk_ps) if risk_ps > 0 else 0,
        "max order size": math.floor(cfg["max_order_value"] / e),
        "cash after buffer": math.floor(usable / e),
        "position cap": math.floor(cfg.get("budget", cash) * cfg.get("max_position_pct", 20) / 100 / e) if product != "MIS" else 10 ** 9,
    }
    qty = max(0, min(limits.values()))
    decided = min(limits, key=limits.get)
    # the loss at the stop must fit the limit INCLUDING charges (brokerage, STT, GST...)
    while qty > 0 and qty * risk_ps + charges("buy", qty, e, product) + charges("sell", qty, s, product) > cfg["max_loss_per_trade"]:
        qty -= 1
        decided = "max loss per trade (incl. charges)"
    c = charges("buy", qty, e, product) + charges("sell", qty, plan["target"], product) if qty else 0
    cs = charges("buy", qty, e, product) + charges("sell", qty, s, product) if qty else 0
    return {"qty": qty, "decided_by": decided, "limits": limits, "value": round(qty * e, 2),
            "max_loss": round(qty * risk_ps + cs, 2), "gain_at_target": round(qty * (plan["target"] - e) - c, 2),
            "charges_round_trip": round(c, 2), "leverage": lev}


def risk_check(plan, sized, cfg, today_log, now_hm, market_open):
    out = []

    def chk(ok, name, detail):
        out.append({"ok": bool(ok), "rule": name, "detail": detail})
    chk(market_open, "Market is open", "NSE regular session 09:15-15:30 IST")
    chk(cfg["no_entries_before"] <= now_hm <= cfg["no_entries_after"], "Inside your entry window",
        "%s to %s IST, now %s" % (cfg["no_entries_before"], cfg["no_entries_after"], now_hm))
    chk(sized["qty"] > 0, "At least one share fits", "decided by %s" % sized["decided_by"])
    chk(sized["max_loss"] <= cfg["max_loss_per_trade"] * 1.05, "Loss at stop fits max loss per trade",
        "Rs %.0f at the stop incl. charges vs limit Rs %.0f" % (sized["max_loss"], cfg["max_loss_per_trade"]))
    rr = (plan["target"] - plan["entry"]) / (plan["entry"] - plan["stop"])
    chk(rr >= cfg["min_reward_risk"], "Reward:risk", "%.2f vs minimum %.2f" % (rr, cfg["min_reward_risk"]))
    used = sum(x.get("max_loss", 0) for x in today_log)
    chk(used + sized["max_loss"] <= cfg["max_daily_loss"], "Daily loss limit",
        "Rs %.0f already at risk today + Rs %.0f vs Rs %.0f" % (used, sized["max_loss"], cfg["max_daily_loss"]))
    chk(len(today_log) < cfg["max_trades_per_day"], "Trades per day",
        "%d of %d used" % (len(today_log), cfg["max_trades_per_day"]))
    chk(plan["symbol"] not in cfg.get("blocked", []), "Not on your blocked list", plan["symbol"])
    return {"pass": all(x["ok"] for x in out), "checks": out}


# ------------------------------------------------------------------ Time Machine

def period_returns(dates, vals, bench=None):
    """Point-to-point returns for 1M..Max. `bench` maps name -> {date: value} (forward-filled
    onto the same dates). Holds >= 1 year also get a CAGR."""
    out = []
    n = len(vals)
    for key, days, yrs in (("1M", 21, 0), ("3M", 63, 0), ("6M", 126, 0), ("1Y", 252, 1), ("3Y", 756, 3),
                           ("5Y", 1260, 5), ("10Y", 2520, 10), ("Max", n - 1, None)):
        if days <= 0 or n <= days:
            continue
        a, b = vals[-1 - days], vals[-1]
        y = yrs if yrs is not None else days / 252
        row = {"period": key, "from": dates[-1 - days], "ret": round((b / a - 1) * 100, 1),
               "cagr": round(((b / a) ** (1 / y) - 1) * 100, 1) if y and y >= 1 and a > 0 else None}
        for name, bm in (bench or {}).items():
            x0, x1 = bm.get(dates[-1 - days]), bm.get(dates[-1])
            row[name] = round((x1 / x0 - 1) * 100, 1) if x0 and x1 else None
        out.append(row)
    return out


def calendar_returns(dates, vals, bench=None):
    """Return in each calendar year (the first and current years are partial and say so)."""
    ends = {}
    for d, v in zip(dates, vals):
        ends[d[:4]] = (d, v)
    years = sorted(ends)
    out = []
    for i, y in enumerate(years):
        start = ends[years[i - 1]] if i else (dates[0], vals[0])
        row = {"year": y, "ret": round((ends[y][1] / start[1] - 1) * 100, 1),
               "partial": i == 0 or i == len(years) - 1}
        for name, bm in (bench or {}).items():
            x0, x1 = bm.get(start[0]), bm.get(ends[y][0])
            row[name] = round((x1 / x0 - 1) * 100, 1) if x0 and x1 else None
        out.append(row)
    return out[-20:]


def drawdown_stats(dates, vals):
    """Worst fall from a peak, when it happened and how long the recovery took."""
    peak, peak_d = vals[0], dates[0]
    worst = (0.0, None, None)
    for d, v in zip(dates, vals):
        if v > peak:
            peak, peak_d = v, d
        dd = v / peak - 1
        if dd < worst[0]:
            worst = (dd, peak_d, d)
    rec = None
    if worst[2]:
        pk = vals[dates.index(worst[1])]
        for d, v in zip(dates[dates.index(worst[2]):], vals[dates.index(worst[2]):]):
            if v >= pk:
                rec = d
                break
    ath = max(vals)
    return {"max_dd_pct": round(worst[0] * 100, 1), "peak": worst[1], "trough": worst[2], "recovered": rec,
            "now_from_high_pct": round((vals[-1] / ath - 1) * 100, 1)}


def hold_odds(dates, vals, days, bench=None):
    """Every real `days`-long hold in the history: how often it made money / beat the benchmark."""
    if len(vals) <= days + 20:
        return None
    rets, beat, nb = [], 0, 0
    for i in range(len(vals) - days):
        r = vals[i + days] / vals[i] - 1
        rets.append(r * 100)
        if bench:
            x0, x1 = bench.get(dates[i]), bench.get(dates[i + days])
            if x0 and x1:
                nb += 1
                beat += r > x1 / x0 - 1
    return {"windows": len(rets), "won_pct": round(sum(1 for x in rets if x > 0) / len(rets) * 100),
            "median": round(_q(rets, .5), 1), "p10": round(_q(rets, .1), 1), "p90": round(_q(rets, .9), 1),
            "worst": round(min(rets), 1), "best": round(max(rets), 1),
            "beat_pct": round(beat / nb * 100) if nb else None}


def fan(closes, horizon=252, n=3000, seed=7, lookback=1260, step=5, block=5):
    """Range of outcomes for the next `horizon` trading days, by replaying 5-day blocks of the
    stock's own daily moves from the last `lookback` days. Returns percentile bands every `step` days."""
    c = closes[-lookback - 1:]
    rets = [c[i] / c[i - 1] for i in range(1, len(c)) if c[i - 1]]
    if len(rets) < 60:
        raise ValueError("Need at least 60 days of price history.")
    rnd = random.Random(seed)
    marks = list(range(step, horizon + 1, step))
    if marks[-1] != horizon:
        marks.append(horizon)
    at = [[] for _ in marks]
    lows = []
    for _ in range(n):
        v, lo, k, mi = 1.0, 1.0, 0, 0
        while k < horizon:
            s = rnd.randrange(0, len(rets) - block)
            for r in rets[s:s + block]:
                if k >= horizon:
                    break
                v *= r
                lo = min(lo, v)
                k += 1
                if mi < len(marks) and k == marks[mi]:
                    at[mi].append(v)
                    mi += 1
        lows.append(lo)
    last = closes[-1]
    bands = [{"day": d, "p10": _q(a, .1) * last, "p25": _q(a, .25) * last, "p50": _q(a, .5) * last,
              "p75": _q(a, .75) * last, "p90": _q(a, .9) * last} for d, a in zip(marks, at)]
    fin = at[-1]
    pr = lambda f: round(sum(1 for x in fin if f(x)) / len(fin) * 100)
    return {"horizon": horizon, "paths": n, "lookback_days": len(rets), "start": last, "bands": bands,
            "p_gain": pr(lambda x: x > 1), "p_up20": pr(lambda x: x >= 1.2), "p_down20": pr(lambda x: x <= .8),
            "median_worst_dip_pct": round((_q(lows, .5) - 1) * 100, 1)}


def _q(vals, p):
    if not vals:
        return None
    s = sorted(vals)
    k = (len(s) - 1) * p
    f = math.floor(k)
    c = min(f + 1, len(s) - 1)
    return s[f] + (s[c] - s[f]) * (k - f)


def hold_simulation(bars, days, n=10000, seed=7, up=10.0, down=-10.0):
    """Long-term 'what if I hold for N trading days': (a) 10,000 bootstrapped paths made of
    the stock's own daily returns, in 5-day blocks to keep streaks; (b) every real past
    N-day window in the history."""
    closes = [b["c"] for b in bars]
    rets = [closes[i] / closes[i - 1] - 1 for i in range(1, len(closes)) if closes[i - 1]]
    if len(rets) < 60:
        raise ValueError("Need at least 60 days of price history.")
    rnd = random.Random(seed)
    finals, worst = [], []
    blk = 5
    for _ in range(n):
        v, lo, k = 1.0, 1.0, 0
        while k < days:
            s = rnd.randrange(0, len(rets) - blk)
            for r in rets[s:s + blk]:
                if k >= days:
                    break
                v *= 1 + r
                lo = min(lo, v)
                k += 1
        finals.append((v - 1) * 100)
        worst.append((lo - 1) * 100)
    hist = [(closes[i + days] / closes[i] - 1) * 100 for i in range(0, len(closes) - days)]
    pos = lambda xs, f: round(sum(1 for x in xs if f(x)) / len(xs) * 100, 1) if xs else None
    return {
        "days": days, "paths": n, "history_windows": len(hist),
        "mc": {"median": _q(finals, .5), "p10": _q(finals, .1), "p90": _q(finals, .9),
               "p_gain": pos(finals, lambda x: x > 0), "p_up": pos(finals, lambda x: x >= up),
               "p_down": pos(finals, lambda x: x <= down), "median_worst_dip": _q(worst, .5),
               "hist_bins": _hist(finals)},
        "history": {"median": _q(hist, .5), "p10": _q(hist, .1), "p90": _q(hist, .9),
                    "p_gain": pos(hist, lambda x: x > 0), "p_up": pos(hist, lambda x: x >= up),
                    "p_down": pos(hist, lambda x: x <= down), "best": max(hist) if hist else None,
                    "worst": min(hist) if hist else None},
        "thresholds": {"up": up, "down": down}, "from": bars[0]["d"], "to": bars[-1]["d"],
        "daily_vol_pct": round(st.pstdev(rets) * 100, 2),
    }


def _hist(xs, bins=24):
    lo, hi = _q(xs, .01), _q(xs, .99)
    if hi <= lo:
        hi = lo + 1
    w = (hi - lo) / bins
    c = [0] * bins
    for x in xs:
        k = int((min(max(x, lo), hi - 1e-9) - lo) / w)
        c[k] += 1
    return [{"from": lo + i * w, "to": lo + (i + 1) * w, "n": c[i]} for i in range(bins)]


def intraday_replay(sessions, plan, entry_hm, until_hm="15:15", n=10000, seed=11):
    """Day-trade replay: from the entry bar to `until`, rebuild the rest of the day n times by
    drawing 5-minute returns from the same time-of-day slots in past sessions; also re-run
    the exact entry/stop/target on every past session's actual bars."""
    days = sorted(sessions)
    slot_rets = {}
    for d in days:
        bs = sessions[d]
        for i in range(1, len(bs)):
            hm = bs[i]["t"][11:16]
            slot_rets.setdefault(hm, []).append(bs[i]["c"] / bs[i - 1]["c"] - 1)
    slots = sorted(h for h in slot_rets if entry_hm < h <= until_hm)
    if not slots:
        raise ValueError("No bars between %s and %s to replay." % (entry_hm, until_hm))
    e, s, t = plan["entry"], plan["stop"], plan["target"]
    rnd = random.Random(seed)
    tgt = stp = 0
    closes, Rs = [], []
    risk = e - s
    for _ in range(n):
        p, done = e, None
        for hm in slots:
            rs = slot_rets[hm]
            p *= 1 + rs[rnd.randrange(len(rs))]
            if p <= s:
                done = "stop"
                break
            if p >= t:
                done = "target"
                break
        if done == "stop":
            stp += 1
            Rs.append(-1.0)
        elif done == "target":
            tgt += 1
            Rs.append((t - e) / risk)
        else:
            Rs.append((p - e) / risk)
        closes.append(p)
    # history: same % stop/target on each past day from the same entry time
    hs = {"sessions": 0, "target": 0, "stop": 0, "neither": 0, "R": []}
    sp, tp = (e - s) / e, (t - e) / e
    for d in days[:-1] if len(days) > 1 else days:
        bs = [b for b in sessions[d] if b["t"][11:16] >= entry_hm]
        if len(bs) < 2:
            continue
        en = bs[0]["c"]
        S, T = en * (1 - sp), en * (1 + tp)
        hs["sessions"] += 1
        res = None
        for b in bs[1:]:
            if b["t"][11:16] > until_hm:
                break
            if b["l"] <= S:
                res = "stop"
                break
            if b["h"] >= T:
                res = "target"
                break
        if res:
            hs[res] += 1
            hs["R"].append(-1.0 if res == "stop" else tp / sp)
        else:
            hs["neither"] += 1
            hs["R"].append((bs[-1]["c"] - en) / (en - S))
    avgR = sum(Rs) / len(Rs)
    hR = sum(hs["R"]) / len(hs["R"]) if hs["R"] else None
    hs.pop("R")
    verdict = ("Positive edge in both the replay and history" if avgR > 0.1 and (hR or 0) > 0.1 else
               "Coin flip: no clear edge" if abs(avgR) <= 0.1 else
               "Negative edge: the stop is hit more than the math needs")
    return {"paths": n, "slots": len(slots), "mc": {"p_target": round(tgt / n * 100, 1), "p_stop": round(stp / n * 100, 1),
            "p_neither": round((n - tgt - stp) / n * 100, 1), "avg_R": round(avgR, 2),
            "median_close": round(_q(closes, .5), 2), "close_p10": round(_q(closes, .1), 2),
            "close_p90": round(_q(closes, .9), 2)},
            "history": dict(hs, avg_R=round(hR, 2) if hR is not None else None), "verdict": verdict,
            "sessions_used": len(days)}
