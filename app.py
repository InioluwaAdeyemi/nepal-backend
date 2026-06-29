"""
Nepal Trading Intelligence — Backend
Scrapes ICE Gasoil prices, persists deals and EBOB history.
Deploy on Railway.app with a Volume mounted at /data for persistence.
"""

from flask import Flask, jsonify, send_from_directory, request
from flask_cors import CORS
import requests
from bs4 import BeautifulSoup
import threading
import time
from datetime import datetime
from collections import deque
import re
import os
import json

app = Flask(__name__, static_folder="templates")
CORS(app)

# ── UPSTASH REST API STORAGE ─────────────────────────────────────────────────
UPSTASH_URL   = os.environ.get("UPSTASH_REDIS_REST_URL", "").rstrip("/")
UPSTASH_TOKEN = os.environ.get("UPSTASH_REDIS_REST_TOKEN", "")

if UPSTASH_URL and UPSTASH_TOKEN:
    print(f"Upstash REST configured: {UPSTASH_URL}", flush=True)
else:
    print("Upstash not configured — data will not persist", flush=True)

def redis_get(key, default=None):
    if not UPSTASH_URL or not UPSTASH_TOKEN:
        return default
    try:
        r = requests.post(
            f"{UPSTASH_URL}",
            headers={"Authorization": f"Bearer {UPSTASH_TOKEN}",
                     "Content-Type": "application/json"},
            json=["GET", key],
            timeout=5
        )
        print(f"Upstash GET ({key}): status={r.status_code} body={r.text[:200]}", flush=True)
        if r.status_code == 200:
            result = r.json().get("result")
            if result is None:
                return default
            # result could be a string (JSON-encoded) or already parsed
            if isinstance(result, str):
                try:
                    return json.loads(result)
                except Exception:
                    return default
            return result
        return default
    except Exception as e:
        print(f"Upstash GET error ({key}): {e}", flush=True)
        return default

def redis_set(key, value):
    if not UPSTASH_URL or not UPSTASH_TOKEN:
        return
    try:
        encoded = json.dumps(value)
        r = requests.post(
            f"{UPSTASH_URL}",
            headers={"Authorization": f"Bearer {UPSTASH_TOKEN}",
                     "Content-Type": "application/json"},
            json=["SET", key, encoded],
            timeout=5
        )
        if r.status_code == 200:
            print(f"Upstash SET ok ({key})", flush=True)
        else:
            print(f"Upstash SET failed ({key}): {r.status_code} {r.text}", flush=True)
    except Exception as e:
        print(f"Upstash SET error ({key}): {e}", flush=True)

# ── PRICE STORE ───────────────────────────────────────────────────────────────
price_store = {
    "prompt": deque(maxlen=500),
    "next":   deque(maxlen=500),
    "status": "initialising",
    "source": None,
    "last_update": None,
    "error": None,
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept-Language": "en-GB,en;q=0.5",
}

# ── PRICE SCRAPERS ────────────────────────────────────────────────────────────
def try_tradingview():
    try:
        payload = {
            "symbols": {"tickers": ["ICEEUR:ULSN2026", "ICEEUR:ULSQ2026"], "query": {"types": []}},
            "columns": ["close", "open", "high", "low", "change_abs"]
        }
        h = {**HEADERS, "Content-Type": "application/json",
             "Origin": "https://www.tradingview.com", "Referer": "https://www.tradingview.com/"}
        r = requests.post("https://scanner.tradingview.com/global/scan",
                          headers=h, json=payload, timeout=10)
        if r.status_code == 200:
            d = r.json()
            result = {}
            for item in d.get("data", []):
                if not item.get("d") or not item["d"][0]:
                    continue
                close, open_, high, low, change = item["d"]
                obj = {"price": close, "open": open_, "high": high, "low": low, "change": change}
                if item["s"] == "ICEEUR:ULSN2026":
                    result["prompt"] = obj
                elif item["s"] == "ICEEUR:ULSQ2026":
                    result["next"] = obj
            if result:
                result["source"] = "TradingView"
                return result
    except Exception as e:
        print(f"TradingView error: {e}", flush=True)
    return None

def try_barchart():
    try:
        url = "https://www.barchart.com/proxies/core-api/v1/quotes/get"
        params = {"symbols": "LFN26,LFQ26",
                  "fields": "lastPrice,openPrice,highPrice,lowPrice,priceChange", "raw": "1"}
        h = {**HEADERS, "Referer": "https://www.barchart.com/", "X-Requested-With": "XMLHttpRequest"}
        r = requests.get(url, headers=h, params=params, timeout=10)
        if r.status_code == 200:
            d = r.json()
            result = {}
            for item in d.get("data", []):
                raw = item.get("raw", {})
                price = raw.get("lastPrice")
                symbol = raw.get("symbol", "")
                if price and 400 < float(price) < 3000:
                    obj = {"price": float(price), "open": raw.get("openPrice"),
                           "high": raw.get("highPrice"), "low": raw.get("lowPrice"),
                           "change": raw.get("priceChange")}
                    if "LFN26" in symbol:
                        result["prompt"] = obj
                    elif "LFQ26" in symbol:
                        result["next"] = obj
            if result:
                result["source"] = "Barchart"
                return result
    except Exception as e:
        print(f"Barchart error: {e}", flush=True)
    return None

def try_investing():
    try:
        url = "https://www.investing.com/commodities/london-gas-oil"
        h = {**HEADERS, "Referer": "https://www.investing.com/",
             "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
        r = requests.get(url, headers=h, timeout=12)
        if r.status_code == 200:
            soup = BeautifulSoup(r.text, "html.parser")
            for sel in ['[data-test="instrument-price-last"]', ".text-5xl",
                        "#last_last", '[class*="price-last"]']:
                el = soup.select_one(sel)
                if el:
                    price_text = re.sub(r"[^\d.]", "", el.get_text(strip=True).replace(",", ""))
                    if price_text:
                        price = float(price_text)
                        if 400 < price < 3000:
                            return {"prompt": {"price": price}, "source": "Investing.com"}
    except Exception as e:
        print(f"Investing.com error: {e}", flush=True)
    return None

def fetch_prices():
    print("Fetching prices...", flush=True)
    for name, fn in [("TradingView", try_tradingview),
                     ("Barchart", try_barchart),
                     ("Investing.com", try_investing)]:
        try:
            result = fn()
            if result:
                ts = datetime.utcnow().isoformat()
                if "prompt" in result and result["prompt"]:
                    price_store["prompt"].append({**result["prompt"], "ts": ts})
                if "next" in result and result.get("next"):
                    price_store["next"].append({**result["next"], "ts": ts})
                price_store["status"] = "live"
                price_store["source"] = result.get("source", name)
                price_store["last_update"] = ts
                price_store["error"] = None
                p = result.get("prompt", {}).get("price", "N/A")
                print(f"[{ts}] OK {name}: {p}", flush=True)
                return True
        except Exception as e:
            print(f"[{name}] Error: {e}", flush=True)
    price_store["status"] = "error"
    price_store["error"] = "All sources failed"
    print("All price sources failed", flush=True)
    return False

def calculate_signal(prices):
    if len(prices) < 5:
        return {"label": "Loading", "direction": "neutral", "confidence": 0,
                "detail": "Building data...", "recommendation": "Gathering price data..."}
    recent = [p["price"] for p in list(prices)[-20:]]
    mid = len(recent) // 2
    avg_early = sum(recent[:mid]) / len(recent[:mid])
    avg_late  = sum(recent[mid:]) / len(recent[mid:])
    diff = avg_late - avg_early
    moves = [abs(recent[i] - recent[i-1]) for i in range(1, len(recent))]
    vol = sum(moves) / len(moves) if moves else 0
    pct = (diff / avg_early * 100) if avg_early else 0
    if abs(pct) < 0.05:
        label, direction, confidence = "Neutral", "neutral", 40
        rec = "Market neutral — monitor closely"
    elif diff > 0:
        confidence = min(90, 50 + abs(pct) * 20)
        label = "Strongly Bullish" if abs(pct) > 0.3 else "Bullish"
        direction = "bullish"
        rec = "Market trending up — consider triggering soon"
    else:
        confidence = min(90, 50 + abs(pct) * 20)
        label = "Strongly Bearish" if abs(pct) > 0.3 else "Bearish"
        direction = "bearish"
        rec = "Market trending down — consider waiting before triggering"
    return {"label": label, "direction": direction, "confidence": round(confidence),
            "detail": f"{'Rising' if diff>=0 else 'Falling'} ${abs(diff):.2f} over session",
            "recommendation": rec, "volatility": round(vol, 2)}

def price_loop():
    while True:
        try:
            fetch_prices()
        except Exception as e:
            print(f"Loop error: {e}", flush=True)
        time.sleep(30)

# ── ROUTES ────────────────────────────────────────────────────────────────────
@app.route("/")
def dashboard():
    return send_from_directory("templates", "index.html")

@app.route("/test-redis")
def test_redis():
    try:
        redis_set("nepal:test", {"ping": "pong", "ts": str(datetime.utcnow())})
        result = redis_get("nepal:test", {})
        return jsonify({"upstash_url": UPSTASH_URL[:30]+"...", "write_read_test": result})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/health")
def health():
    return jsonify({
        "status": "Nepal Trading Intelligence Backend",
        "price_status": price_store["status"],
        "source": price_store["source"],
        "last_update": price_store["last_update"],
        "prompt_ticks": len(price_store["prompt"]),
        "next_ticks": len(price_store["next"]),
        "data_dir": DATA_DIR,
    })

@app.route("/prices")
def get_prices():
    prompt_list = list(price_store["prompt"])
    next_list   = list(price_store["next"])
    latest_prompt = prompt_list[-1] if prompt_list else None
    latest_next   = next_list[-1]   if next_list   else None
    spread = round(latest_prompt["price"] - latest_next["price"], 2) \
             if latest_prompt and latest_next else None
    return jsonify({
        "status":      price_store["status"],
        "source":      price_store["source"],
        "last_update": price_store["last_update"],
        "prompt": {
            **(latest_prompt or {}),
            "signal":  calculate_signal(price_store["prompt"]),
            "history": [p["price"] for p in prompt_list[-60:]],
        },
        "next": {
            **(latest_next or {}),
            "signal":  calculate_signal(price_store["next"]),
            "history": [p["price"] for p in next_list[-60:]],
        },
        "spread":      spread,
        "spread_avg":  12.50,
        "tick_count":  len(prompt_list),
    })

@app.route("/history")
def get_history():
    return jsonify({
        "prompt": list(price_store["prompt"]),
        "next":   list(price_store["next"]),
        "count":  len(price_store["prompt"]),
    })

@app.route("/signal")
def get_signal():
    return jsonify(calculate_signal(price_store["prompt"]))

# ── DEALS PERSISTENCE ─────────────────────────────────────────────────────────
@app.route("/deals", methods=["GET"])
def get_deals():
    data = redis_get("nepal:deals", {"deals": []})
    return jsonify(data)

@app.route("/deals", methods=["POST"])
def save_deals():
    try:
        data = request.get_json()
        redis_set("nepal:deals", data)
        return jsonify({"status": "saved"})
    except Exception as e:
        print(f"Save deals error: {e}", flush=True)
        return jsonify({"status": "error"}), 500

# ── EBOB HISTORY PERSISTENCE ─────────────────────────────────────────────────
@app.route("/ebob-history", methods=["GET"])
def get_ebob_history():
    data = redis_get("nepal:ebob", {"prompt": [], "next": []})
    return jsonify(data)

@app.route("/ebob-history", methods=["POST"])
def save_ebob_history():
    try:
        data = request.get_json()
        redis_set("nepal:ebob", data)
        return jsonify({"status": "saved"})
    except Exception as e:
        print(f"EBOB save error: {e}", flush=True)
        return jsonify({"status": "error"}), 500

# ── STARTUP ───────────────────────────────────────────────────────────────────
# Gunicorn skips __main__ so start background thread at module level
print("Nepal Trading Intelligence Backend starting...", flush=True)
fetch_prices()
_thread = threading.Thread(target=price_loop, daemon=True)
_thread.start()
print("Price loop started.", flush=True)
