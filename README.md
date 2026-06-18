# Nepal Trading Intelligence — Backend

Price feed server for the Nepal Trading Intelligence Dashboard.
Scrapes ICE Gasoil prices from multiple sources every 30 seconds.

## Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /` | Health check |
| `GET /prices` | Latest prices + momentum signal |
| `GET /history` | Full tick history |
| `GET /signal` | Directional signal only |

## Deploy on Railway (Free)

1. Go to **railway.app** and sign up (free, no credit card)
2. Click **"New Project"** → **"Deploy from GitHub repo"**
3. Upload this folder to a new GitHub repo first, OR use **"Deploy from local"**
4. Railway auto-detects Python and installs requirements
5. Your backend will be live at a URL like: `https://nepal-backend.up.railway.app`
6. Copy that URL into the dashboard config

## Deploy on Render (Free Alternative)

1. Go to **render.com** and sign up
2. New → Web Service → Connect your GitHub repo
3. Build Command: `pip install -r requirements.txt`
4. Start Command: `gunicorn app:app --workers 2 --timeout 60 --bind 0.0.0.0:$PORT`
5. Free tier — service sleeps after 15min inactivity (wakes on request)

## Local Testing

```bash
pip install -r requirements.txt
python app.py
# Backend runs at http://localhost:5000
```

## Data Sources (tried in order)

1. TradingView Scanner (ICEEUR:ULSN2026, ICEEUR:ULSQ2026)
2. Barchart (LFN26, LFQ26)
3. Yahoo Finance (LFN26.NYM)
4. Investing.com (London Gas Oil page)
5. MarketWatch (gas00)

First source that returns a valid price wins.
Refreshes every 30 seconds.
