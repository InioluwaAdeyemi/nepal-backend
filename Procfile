"""
Nepal Trading Intelligence — Price Feed Backend
Scrapes ICE Gasoil prices from multiple sources and serves them via API.
Deploy on Railway.app (free tier) for live use.
"""

from flask import Flask, jsonify
from flask_cors import CORS
import requests
from bs4 import BeautifulSoup
import threading
import time
import json
from datetime import datetime
from collections import deque
import re

app = Flask(__name__, static_folder="templates", static_url_path="")
CORS(app)  # Allow all origins so the dashboard can call this

# ─── PRICE STORE ─────────────────────────────────────────────────────────────
# Keep last 500 ticks per contract — enough for momentum/trend analysis
price_store = {
    "prompt": deque(maxlen=500),   # July ICE
    "next":   deque(maxlen=500),   # August ICE
    "status": "initialising",
    "source": None,
    "last_update": None,
    "error": None,
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "en-GB,en;q=0.5",
    "Accept-Encoding": "gzip, deflate, br",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}

# ─── SCRAPING FUNCTIONS ───────────────────────────────────────────────────────

def try_investing_com():
    """Scrape Investing.com for ICE Gasoil price."""
    try:
        url = "https://www.investing.com/commodities/london-gas-oil"
        h = {
            **HEADERS,
            "Referer": "https://www.investing.com/",
            "TE": "Trailers",
        }
        r = requests.get(url, headers=h, timeout=10)
        if r.status_code != 200:
            return None

        soup = BeautifulSoup(r.text, "html.parser")

        # Try multiple selectors — investing.com changes their HTML
        selectors = [
            '[data-test="instrument-price-last"]',
            '.text-5xl',
            '#last_last',
            '.instrument-price_last__KQzyA',
            '[class*="price-last"]',
            '[class*="last-price"]',
        ]
        for sel in selectors:
            el = soup.select_one(sel)
            if el:
                price_text = el.get_text(strip=True).replace(",", "")
                price = float(re.sub(r"[^\d.]", "", price_text))
                if 400 < price < 3000:  # sanity check
                    return {"price": price, "source": "Investing.com"}
        return None
    except Exception as e:
        return None


def try_marketwatch():
    """Scrape MarketWatch for ICE Gasoil price."""
    try:
        url = "https://www.marketwatch.com/investing/future/gas00?countrycode=uk"
        h = {
            **HEADERS,
            "Referer": "https://www.marketwatch.com/",
        }
        r = requests.get(url, headers=h, timeout=10)
        if r.status_code != 200:
            return None

        soup = BeautifulSoup(r.text, "html.parser")

        selectors = [
            ".intraday__price .value",
            '[class*="price__value"]',
            ".bgPrice .price",
            '[class*="last-price"]',
            ".intraday__data .value",
        ]
        for sel in selectors:
            el = soup.select_one(sel)
            if el:
                price_text = el.get_text(strip=True).replace(",", "")
                price = float(re.sub(r"[^\d.]", "", price_text))
                if 400 < price < 3000:
                    return {"price": price, "source": "MarketWatch"}
        return None
    except Exception as e:
        return None


def try_barchart():
    """Try Barchart's internal API for ICE Gasoil."""
    try:
        # Barchart uses LF prefix for ICE Gasoil (London Gas Oil)
        url = "https://www.barchart.com/proxies/core-api/v1/quotes/get"
        params = {
            "symbols": "LFN26,LFQ26",  # July and August 2026
            "fields": "lastPrice,openPrice,highPrice,lowPrice,priceChange,percentChange,tradeTime",
            "raw": "1"
        }
        h = {
            **HEADERS,
            "Referer": "https://www.barchart.com/futures/quotes/LF*0/futures-prices",
            "X-Requested-With": "XMLHttpRequest",
        }
        r = requests.get(url, headers=h, params=params, timeout=10)
        if r.status_code == 200:
            d = r.json()
            if d.get("data"):
                result = {}
                for item in d["data"]:
                    raw = item.get("raw", {})
                    price = raw.get("lastPrice")
                    symbol = raw.get("symbol", "")
                    if price and "LFN26" in symbol:
                        result["prompt"] = {
                            "price": float(price),
                            "open": raw.get("openPrice"),
                            "high": raw.get("highPrice"),
                            "low": raw.get("lowPrice"),
                            "change": raw.get("priceChange"),
                            "pct_change": raw.get("percentChange"),
                        }
                    elif price and "LFQ26" in symbol:
                        result["next"] = {
                            "price": float(price),
                            "open": raw.get("openPrice"),
                            "high": raw.get("highPrice"),
                            "low": raw.get("lowPrice"),
                        }
                if result:
                    result["source"] = "Barchart"
                    return result
        return None
    except Exception as e:
        return None


def try_yahoo_finance():
    """Try Yahoo Finance for ICE Gasoil — LFN26 ticker."""
    try:
        # Yahoo Finance tickers for ICE Gasoil futures
        tickers = ["LFN26.NYM", "LFQ26.NYM", "LF=F"]
        results = {}

        for ticker in tickers:
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
            params = {"interval": "2m", "range": "1d"}
            h = {**HEADERS, "Accept": "application/json"}
            r = requests.get(url, headers=h, params=params, timeout=8)
            if r.status_code == 200:
                d = r.json()
                meta = d.get("chart", {}).get("result", [{}])[0].get("meta", {})
                price = meta.get("regularMarketPrice")
                if price and 400 < float(price) < 3000:
                    key = "prompt" if "N26" in ticker or ticker == "LF=F" else "next"
                    results[key] = {
                        "price": float(price),
                        "open": meta.get("regularMarketOpen"),
                        "high": meta.get("regularMarketDayHigh"),
                        "low": meta.get("regularMarketDayLow"),
                        "change": meta.get("regularMarketChange"),
                    }

        if results:
            results["source"] = "Yahoo Finance"
            return results
        return None
    except Exception as e:
        return None


def try_tradingview_scanner():
    """Try TradingView's public scanner endpoint."""
    try:
        url = "https://scanner.tradingview.com/global/scan"
        payload = {
            "symbols": {
                "tickers": ["ICEEUR:ULSN2026", "ICEEUR:ULSQ2026"],
                "query": {"types": []}
            },
            "columns": ["close", "open", "high", "low", "change", "change_abs", "volume"]
        }
        h = {
            **HEADERS,
            "Content-Type": "application/json",
            "Origin": "https://www.tradingview.com",
            "Referer": "https://www.tradingview.com/",
        }
        r = requests.post(url, headers=h, json=payload, timeout=10)
        if r.status_code == 200:
            d = r.json()
            result = {}
            if d.get("data"):
                for item in d["data"]:
                    if not item.get("d") or not item["d"][0]:
                        continue
                    close, open_, high, low, change, change_abs, vol = item["d"]
                    obj = {
                        "price": close,
                        "open": open_,
                        "high": high,
                        "low": low,
                        "change": change_abs,
                    }
                    if item["s"] == "ICEEUR:ULSN2026":
                        result["prompt"] = obj
                    elif item["s"] == "ICEEUR:ULSQ2026":
                        result["next"] = obj
            if result:
                result["source"] = "TradingView"
                return result
        return None
    except Exception as e:
        return None


# ─── MAIN FETCH LOOP ──────────────────────────────────────────────────────────

def fetch_prices():
    """Try all sources in order, use the first that works."""
    sources = [
        ("TradingView", try_tradingview_scanner),
        ("Barchart", try_barchart),
        ("Yahoo Finance", try_yahoo_finance),
        ("Investing.com", try_investing_com),
        ("MarketWatch", try_marketwatch),
    ]

    for name, fn in sources:
        try:
            result = fn()
            if result:
                now = datetime.utcnow()
                ts = now.isoformat()

                # Handle both single-price and dual-price returns
                if "prompt" in result:
                    prompt = result["prompt"]
                    price_store["prompt"].append({
                        "price": prompt["price"],
                        "open": prompt.get("open"),
                        "high": prompt.get("high"),
                        "low": prompt.get("low"),
                        "change": prompt.get("change"),
                        "ts": ts
                    })
                elif "price" in result:
                    # Single price result
                    price_store["prompt"].append({
                        "price": result["price"],
                        "ts": ts
                    })

                if "next" in result:
                    nxt = result["next"]
                    price_store["next"].append({
                        "price": nxt["price"],
                        "open": nxt.get("open"),
                        "high": nxt.get("high"),
                        "low": nxt.get("low"),
                        "ts": ts
                    })

                price_store["status"] = "live"
                price_store["source"] = result.get("source", name)
                price_store["last_update"] = ts
                price_store["error"] = None

                print(f"[{ts}] ✓ {name}: prompt={price_store['prompt'][-1]['price'] if price_store['prompt'] else 'N/A'}")
                return True
        except Exception as e:
            print(f"[{name}] Error: {e}")
            continue

    price_store["status"] = "error"
    price_store["error"] = "All sources failed"
    print(f"[{datetime.utcnow().isoformat()}] ✗ All sources failed")
    return False


def price_loop():
    """Background thread — fetch prices every 30 seconds."""
    while True:
        try:
            fetch_prices()
        except Exception as e:
            print(f"Price loop error: {e}")
        time.sleep(30)


# ─── MOMENTUM / SIGNAL CALCULATION ───────────────────────────────────────────

def calculate_signal(prices):
    """Calculate directional signal from price history."""
    if len(prices) < 5:
        return {"label": "Loading", "direction": "neutral", "confidence": 0, "detail": "Building data..."}

    recent = [p["price"] for p in list(prices)[-20:]]

    # Split into early and late halves
    mid = len(recent) // 2
    early = recent[:mid]
    late = recent[mid:]

    avg_early = sum(early) / len(early)
    avg_late = sum(late) / len(late)
    diff = avg_late - avg_early

    # Volatility
    moves = [abs(recent[i] - recent[i-1]) for i in range(1, len(recent))]
    vol = sum(moves) / len(moves) if moves else 0

    # Momentum strength
    pct_move = (diff / avg_early * 100) if avg_early else 0

    if abs(pct_move) < 0.05:
        label, direction, confidence = "Neutral", "neutral", 40
        detail = f"Low momentum · Vol: ${vol:.2f}/tick"
    elif diff > 0:
        confidence = min(90, 50 + abs(pct_move) * 20)
        if abs(pct_move) > 0.3:
            label = "Strongly Bullish"
        else:
            label = "Bullish"
        direction = "bullish"
        detail = f"Rising +${diff:.2f} over session · Vol: ${vol:.2f}/tick"
    else:
        confidence = min(90, 50 + abs(pct_move) * 20)
        if abs(pct_move) > 0.3:
            label = "Strongly Bearish"
        else:
            label = "Bearish"
        direction = "bearish"
        detail = f"Falling -${abs(diff):.2f} over session · Vol: ${vol:.2f}/tick"

    # Trigger recommendation
    if direction == "bearish" and confidence > 60:
        recommendation = "⏳ Market trending down — consider waiting before triggering"
    elif direction == "bullish" and confidence > 60:
        recommendation = "⚡ Market trending up — consider triggering soon"
    else:
        recommendation = "➡️ Market neutral — monitor closely"

    return {
        "label": label,
        "direction": direction,
        "confidence": round(confidence),
        "detail": detail,
        "recommendation": recommendation,
        "volatility": round(vol, 2),
        "session_move": round(diff, 2),
    }


# ─── API ENDPOINTS ────────────────────────────────────────────────────────────

@app.route("/")
def dashboard():
    """Serve the trading dashboard."""
    return app.send_static_file("index.html")


@app.route("/health")
def health():
    return jsonify({
        "status": "Nepal Trading Intelligence Backend",
        "price_status": price_store["status"],
        "source": price_store["source"],
        "last_update": price_store["last_update"],
        "prompt_ticks": len(price_store["prompt"]),
        "next_ticks": len(price_store["next"]),
    })


@app.route("/prices")
def get_prices():
    """Main endpoint — returns latest prices + signal."""
    prompt_list = list(price_store["prompt"])
    next_list = list(price_store["next"])

    latest_prompt = prompt_list[-1] if prompt_list else None
    latest_next = next_list[-1] if next_list else None

    # Calculate spread
    spread = None
    if latest_prompt and latest_next:
        spread = round(latest_prompt["price"] - latest_next["price"], 2)

    # Calculate signals
    prompt_signal = calculate_signal(price_store["prompt"])
    next_signal = calculate_signal(price_store["next"])

    return jsonify({
        "status": price_store["status"],
        "source": price_store["source"],
        "last_update": price_store["last_update"],
        "prompt": {
            **(latest_prompt or {}),
            "signal": prompt_signal,
            "history": [p["price"] for p in prompt_list[-60:]],  # last 60 ticks
        },
        "next": {
            **(latest_next or {}),
            "signal": next_signal,
            "history": [p["price"] for p in next_list[-60:]],
        },
        "spread": spread,
        "spread_avg": 12.50,
        "tick_count": len(prompt_list),
    })


@app.route("/history")
def get_history():
    """Full tick history for charting."""
    return jsonify({
        "prompt": list(price_store["prompt"]),
        "next": list(price_store["next"]),
        "count": len(price_store["prompt"]),
    })


@app.route("/signal")
def get_signal():
    """Just the directional signal — lightweight endpoint."""
    return jsonify(calculate_signal(price_store["prompt"]))


# ─── STARTUP ──────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("Starting Nepal Trading Intelligence Backend...")
    print("Fetching initial prices...")

    # Fetch immediately on startup
    fetch_prices()

    # Start background refresh loop
    t = threading.Thread(target=price_loop, daemon=True)
    t.start()

    print(f"Backend running. Status: {price_store['status']}")
    print("Endpoints: /prices  /history  /signal")

    app.run(host="0.0.0.0", port=5000, debug=False)
