"""Zerodha Kite through the official hosted MCP server (https://mcp.kite.trade/mcp),
bridged with `npx mcp-remote` (the same bridge Claude Desktop uses, sharing its
saved login in ~/.mcp-auth).

Used efficiently: one long-lived bridge process, every quote request batched into a
single call (up to 500 instruments, NSE and BSE mixed), a 15-second quote cache, and
a 5-minute back-off after a failure so a dead session never slows the pages down.

READ-ONLY BY DESIGN. Only the tool/mode pairs in READ_ONLY can be called; there
is no code path that places, modifies or cancels an order, GTT or alert, or
logs out. Changing that requires editing this file on purpose.
"""
import json
import os
import shutil
import subprocess
import threading
import time

KITE_URL = "https://mcp.kite.trade/mcp"
KITE_PAGE = "https://kite.zerodha.com/"

READ_ONLY = {
    "portfolio": {"holdings", "positions", "margins", "profile"},
    "market": {"quote", "ltp", "ohlc", "search", "historical"},
    "mutual_funds": {"holdings"},
    "session": {"status"},
}


class KiteError(Exception):
    pass


class KiteBlocked(KiteError):
    pass


def npx_path():
    extra = ["/opt/homebrew/bin", "/usr/local/bin", os.path.expanduser("~/.nvm/versions/node"), "/usr/bin"]
    return shutil.which("npx", path=os.pathsep.join([os.environ.get("PATH", "")] + extra))


def guard(tool, args):
    """Raise KiteBlocked unless this is an allow-listed read-only call."""
    mode = (args or {}).get("mode")
    if tool not in READ_ONLY or mode not in READ_ONLY[tool]:
        raise KiteBlocked("Blocked: Kite '%s' mode '%s' is not a read-only call. The dashboard never "
                          "changes your holdings or orders." % (tool, mode))


class Bridge:
    """One long-lived `npx mcp-remote` process. A single reader thread files every reply by id,
    so a slow or timed-out call can never swallow the answer meant for the next one."""

    def __init__(self):
        self.p = None
        self.lock = threading.Lock()          # one request at a time over stdio
        self.next_id = 10
        self.replies = {}
        self.cv = threading.Condition()

    def _start(self):
        npx = npx_path()
        if not npx:
            raise KiteError("Node.js (npx) is not installed, so Kite can't be reached. Install Node from nodejs.org.")
        env = dict(os.environ)
        env["PATH"] = os.pathsep.join([os.path.dirname(npx), env.get("PATH", "")])
        self.p = subprocess.Popen([npx, "-y", "mcp-remote", KITE_URL], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                  encoding="utf-8", env=env, **({"creationflags": 0x08000000} if os.name == "nt" else {}))
        with self.cv:
            self.replies.clear()
        threading.Thread(target=self._reader, args=(self.p,), daemon=True).start()
        self._send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                    "params": {"protocolVersion": "2025-03-26", "capabilities": {},
                               "clientInfo": {"name": "india-trader-dashboard", "version": "2.0"}}})
        r = self._wait(1, 120)
        if not r or "result" not in r:
            self.close()
            raise KiteError("Kite MCP did not start. Open Claude Desktop once and log in to Kite, then retry.")
        self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _reader(self, proc):
        for line in proc.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if "id" in m:
                with self.cv:
                    self.replies[m["id"]] = m
                    self.cv.notify_all()
        with self.cv:
            self.cv.notify_all()

    def _send(self, o):
        self.p.stdin.write(json.dumps(o) + "\n")
        self.p.stdin.flush()

    def _wait(self, rid, timeout):
        end = time.time() + timeout
        with self.cv:
            while rid not in self.replies:
                left = end - time.time()
                if left <= 0 or not self.p or self.p.poll() is not None:
                    return None
                self.cv.wait(min(left, 1.0))
            return self.replies.pop(rid)

    def close(self):
        if self.p:
            try:
                self.p.kill()
            except OSError:
                pass
        self.p = None

    def call(self, tool, args, timeout=60):
        guard(tool, args)
        r = None
        with self.lock:
            for attempt in (0, 1):
                try:
                    if not self.p or self.p.poll() is not None:
                        self._start()
                    self.next_id += 1
                    rid = self.next_id
                    self._send({"jsonrpc": "2.0", "id": rid, "method": "tools/call",
                                "params": {"name": tool, "arguments": args}})
                    r = self._wait(rid, timeout)
                    if r is None:
                        raise KiteError("Kite did not answer in %ds." % timeout)
                    break
                except (OSError, ValueError) as e:
                    self.close()
                    if attempt:
                        raise KiteError("Kite connection failed: %s" % e)
                except KiteError:
                    self.close()
                    if attempt:
                        raise
        if "error" in r:
            raise KiteError("Kite: %s" % (r["error"].get("message") or r["error"]))
        res = r.get("result") or {}
        if res.get("structuredContent") is not None:
            data = res["structuredContent"]
        else:
            txt = "".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
            try:
                data = json.loads(txt)
            except ValueError:
                if res.get("isError") or txt.lower().startswith(("failed", "error")):
                    raise KiteError("Kite: %s" % txt[:300])
                data = {"text": txt}
        if res.get("isError"):
            raise KiteError("Kite: %s" % (json.dumps(data)[:300]))
        return data


BRIDGE = Bridge()


# After a failure, don't make every page wait on Kite again: skip it for a few minutes.
_PAUSE = {"until": 0, "why": None}
_QCACHE = {}
_NO_PERMISSION = set()


def available():
    return bool(npx_path())


def healthy():
    return available() and time.time() >= _PAUSE["until"]


def pause_reason():
    return _PAUSE["why"] if time.time() < _PAUSE["until"] else None


def _guarded_call(tool, args, timeout=60):
    if time.time() < _PAUSE["until"]:
        raise KiteError("Kite skipped for a few minutes after: %s" % _PAUSE["why"])
    try:
        return BRIDGE.call(tool, args, timeout)
    except KiteBlocked:
        raise
    except KiteError as e:
        msg = str(e)
        if "permission" not in msg.lower():
            _PAUSE.update(until=time.time() + 300, why=msg[:160])
        raise


def warm():
    """Start the MCP bridge in the background so the first real call is fast."""
    def go():
        try:
            _guarded_call("session", {"mode": "status"}, timeout=120)
        except KiteError:
            pass
    if available():
        threading.Thread(target=go, daemon=True).start()


def _rows(d):
    if isinstance(d, list):
        return d
    return d.get("data") or []


def holdings():
    d = _guarded_call("portfolio", {"mode": "holdings", "type": "full", "limit": 500})
    out = []
    for h in _rows(d):
        qty = (h.get("quantity") or 0) + (h.get("t1_quantity") or 0)
        if qty <= 0:
            continue
        out.append({"symbol": h.get("tradingsymbol"), "exchange": h.get("exchange"), "isin": h.get("isin"),
                    "qty": qty, "avg": h.get("average_price"), "price": h.get("last_price"),
                    "prev_close": h.get("close_price"), "pnl": h.get("pnl"),
                    "day_change_pct": h.get("day_change_percentage")})
    return out


def mf_holdings():
    d = _guarded_call("mutual_funds", {"mode": "holdings"})
    out = []
    for h in _rows(d):
        out.append({"fund": h.get("fund") or h.get("tradingsymbol"), "isin": h.get("tradingsymbol"),
                    "folio": h.get("folio"), "units": h.get("quantity"), "avg_nav": h.get("average_price"),
                    "nav": h.get("last_price"), "pnl": h.get("pnl")})
    return out


def positions():
    return _guarded_call("portfolio", {"mode": "positions"})


def margins():
    return _guarded_call("portfolio", {"mode": "margins"})


def _instrument(x):
    x = str(x).upper()
    return x if ":" in x else "NSE:" + x


def quotes(symbols, ttl=15):
    """Live quotes for many instruments in ONE call (Kite allows 500). Accepts 'RELIANCE',
    'NSE:RELIANCE', 'BSE:AMBALALSA' or index names like 'BSE:SENSEX'. Returns {input: quote}."""
    want = {}
    for s in symbols:
        want.setdefault(_instrument(s), s)
    now = time.time()
    out, ask = {}, []
    for ins, s in want.items():
        hit = _QCACHE.get(ins)
        if hit and now - hit[0] < ttl:
            out[s] = hit[1]
        else:
            ask.append(ins)
    for i in range(0, len(ask), 500):
        d = _guarded_call("market", {"mode": "quote", "instruments": ask[i:i + 500]})
        for k, v in ((d or {}).get("data") or {}).items():
            q = parse_quote(k, v)
            _QCACHE[k] = (now, q)
            if k in want:
                out[want[k]] = q
    return out


def parse_quote(k, v):
    ex, s = k.split(":", 1) if ":" in k else ("NSE", k)
    o = v.get("ohlc") or {}
    price, pc = v.get("last_price"), o.get("close")
    return {"symbol": s, "exchange": ex, "price": price, "prev_close": pc, "open": o.get("open"),
            "high": o.get("high"), "low": o.get("low"), "volume": v.get("volume"),
            "vwap": v.get("average_price"), "circuit_low": v.get("lower_circuit_limit"),
            "circuit_high": v.get("upper_circuit_limit"), "as_of": v.get("timestamp"),
            "last_trade": v.get("last_trade_time"),
            "change_pct": round((price / pc - 1) * 100, 2) if price and pc else None,
            "source": {"name": "Zerodha Kite (MCP) %s" % ex, "url": KITE_PAGE}}


def ohlc(instruments):
    """Last price + day OHLC for many instruments (indices included) in one call."""
    d = _guarded_call("market", {"mode": "ohlc", "instruments": [_instrument(x) for x in instruments][:500]})
    return {k: parse_quote(k, v) for k, v in ((d or {}).get("data") or {}).items()}


def historical(token, interval="day", frm=None, to=None):
    """Kite candles. Many personal logins get 'Insufficient permission'; that answer is remembered
    so the dashboard goes straight to Yahoo next time."""
    if "historical" in _NO_PERMISSION:
        raise KiteError("Kite historical candles are not enabled on this login.")
    try:
        d = _guarded_call("market", {"mode": "historical", "instrument_token": int(token), "interval": interval,
                                     "from_date": frm, "to_date": to}, timeout=60)
    except KiteError as e:
        if "permission" in str(e).lower():
            _NO_PERMISSION.add("historical")
        raise
    rows = d.get("data") if isinstance(d, dict) else d
    return rows or []


def search(q, limit=10):
    d = _guarded_call("market", {"mode": "search", "query": str(q)[:40], "limit": int(limit)})
    return [r for r in _rows(d) if r.get("instrument_type") == "EQ" and r.get("exchange") in ("NSE", "BSE")]


def status():
    _PAUSE.update(until=0, why=None)            # a manual check always tries again
    return _guarded_call("session", {"mode": "status"}, timeout=120)
