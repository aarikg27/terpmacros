# Terp Macros

Search the day's UMD dining hall menu (Yahentamitsi, South Campus, 251 North),
pick how much you took, and get per-meal calorie/protein/carb/fat totals to
log in Google Health. Menu and nutrition data come live from nutrition.umd.edu.
Your log is stored in your phone's browser, so there's no database.

## Run locally
    pip install -r requirements.txt
    uvicorn app:app --reload
Open http://localhost:8000

## Deploy free on Render
1. Push this folder to a GitHub repo.
2. Render dashboard -> New -> Blueprint -> pick the repo (it reads render.yaml).
   Or: New -> Web Service, Build `pip install -r requirements.txt`,
   Start `uvicorn app:app --host 0.0.0.0 --port $PORT`, Instance type Free.
3. Open the .onrender.com URL on your phone -> Share -> Add to Home Screen.

Free instances sleep after 15 min idle; the first open after that takes
~30-60s to wake up.

## Portion sizes
UMD lists most items per ounce. The app converts hand sizes to ounces:
palm/scoop ~4 oz, fist ~5 oz (rice, pasta, potatoes), cupped hand ~2 oz,
thumb ~0.5 oz (sauces). "Use servings instead" lets you set a raw multiplier.
