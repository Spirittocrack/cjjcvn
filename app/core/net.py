# free signals: https://194-242-56-10.sslip.io/m/gh
"""HTTP fetching for the India dashboard: one place for headers, caching,
polite per-host rate limits and source records.

Every value the dashboard shows carries a `source` dict made by `src()` so the
page can link to where the number came from.
"""
import gzip
import json
import threading
import time
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
UA_BROWSER = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

# Seconds between two requests to the same host (be polite, avoid bans).
MIN_GAP = {
    "www.nseindia.com": 0.35, "nsearchives.nseindia.com": 0.35,
    "www.screener.in": 1.2, "query2.finance.yahoo.com": 0.25, "query1.finance.yahoo.com": 0.5,
    "news.google.com": 0.5, "api.mfapi.in": 0.2, "niftyindices.com": 0.5,
}


class FetchError(Exception):
    pass


_cache = {}
_cache_lock = threading.Lock()
_host_lock = {}
_host_last = {}
_meta_lock = threading.Lock()


def now_ist():
    return datetime.now(IST)


def src(name, url, note=None):
    d = {"name": name, "url": url, "fetched_at": now_ist().strftime("%Y-%m-%d %H:%M IST")}
    if note:
        d["note"] = note
    return d


def _host(url):
    return url.split("/")[2] if "://" in url else ""


def _wait_turn(host):
    with _meta_lock:
        lk = _host_lock.setdefault(host, threading.Lock())
    with lk:
        gap = MIN_GAP.get(host, 0.1)
        last = _host_last.get(host, 0)
        d = time.time() - last
        if d < gap:
            time.sleep(gap - d)
        _host_last[host] = time.time()


def _http(url, headers, timeout):
    """The only function that touches the network. Tests replace it."""
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            enc = (r.headers.get("Content-Encoding") or "").lower()
            if enc == "gzip":
                raw = gzip.decompress(raw)
            elif enc == "deflate":
                raw = zlib.decompress(raw)
            return r.status, raw
    except urllib.error.HTTPError as e:
        return e.code, e.read() or b""
    except (urllib.error.URLError, OSError) as e:
        raise FetchError("Could not reach %s (%s)" % (_host(url), getattr(e, "reason", e)))


def fetch(url, headers=None, ttl=0, timeout=20, ua=UA_BROWSER, retries=1):
    """GET a URL and return text. Cached for `ttl` seconds. Raises FetchError."""
    if ttl:
        with _cache_lock:
            hit = _cache.get(url)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
    h = {"User-Agent": ua, "Accept-Encoding": "gzip", "Accept-Language": "en-IN,en;q=0.9"}
    h.update(headers or {})
    last = None
    for attempt in range(retries + 1):
        _wait_turn(_host(url))
        code, raw = _http(url, h, timeout)
        if code == 200:
            text = raw.decode("utf-8", errors="replace")
            if ttl:
                with _cache_lock:
                    _cache[url] = (time.time(), text)
            return text
        last = code
        if code in (429, 503) and attempt < retries:
            time.sleep(1.5 * (attempt + 1))
            continue
        break
    raise FetchError("%s answered HTTP %s" % (_host(url), last))


def fetch_json(url, headers=None, ttl=0, timeout=20, ua=UA_BROWSER, retries=1):
    text = fetch(url, headers, ttl, timeout, ua, retries)
    try:
        return json.loads(text)
    except ValueError:
        raise FetchError("%s did not return JSON" % _host(url))


def clear_cache():
    with _cache_lock:
        _cache.clear()
