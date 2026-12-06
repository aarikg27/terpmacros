"""Terp Macros: search today's UMD dining hall menu and total up your macros.

Data comes from the public site nutrition.umd.edu. Nothing is stored on the
server; your food log lives in your phone's browser (localStorage).
"""
import asyncio
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
from bs4 import BeautifulSoup
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

BASE = "https://nutrition.umd.edu"
HALLS = {"19": "Yahentamitsi", "16": "South Campus", "51": "251 North"}
MENU_TTL = 30 * 60  # menus can change during the day, refresh every 30 min

app = FastAPI(title="Terp Macros")
client = httpx.AsyncClient(
    timeout=20, follow_redirects=True, headers={"User-Agent": "TerpMacros/1.0 (personal use)"}
)
_menu_cache: dict[tuple[str, str], tuple[float, dict]] = {}
_label_cache: dict[str, dict] = {}
_label_sem = asyncio.Semaphore(4)


async def fetch(path: str, params: dict) -> httpx.Response:
    """GET from nutrition.umd.edu, retrying once on a hiccup."""
    for attempt in range(2):
        try:
            r = await client.get(BASE + path, params=params)
            r.raise_for_status()
            return r
        except httpx.HTTPError:
            if attempt:
                raise
            await asyncio.sleep(0.8)

DATE_RE = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")
REC_RE = re.compile(r"^[0-9A-Za-z]+\*\d+$")


def _clean(text: str) -> str:
    return " ".join(text.replace("\xa0", " ").split())


def parse_menu(html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    meals, items = [], []
    for tab in soup.select("a[role=tab]"):
        pane_id = (tab.get("href") or "").lstrip("#")
        meal = _clean(tab.get_text())
        pane = soup.find(id=pane_id) if pane_id else None
        if not pane:
            continue
        meals.append(meal)
        for card in pane.select("div.card"):
            title = card.select_one(".card-title")
            station = _clean(title.get_text()) if title else ""
            for a in card.select("a.menu-item-name"):
                rec = parse_qs(urlparse(a.get("href", "")).query).get("RecNumAndPort", [None])[0]
                if not rec:
                    continue
                row = a.find_parent(class_="menu-item-row")
                tags = [img.get("alt", "") for img in row.select("img.nutri-icon")] if row else []
                items.append(
                    {"name": _clean(a.get_text()), "rec": rec, "station": station, "meal": meal, "tags": tags}
                )
    return {"meals": meals, "items": items}


def _num(pattern: str, text: str):
    m = re.search(pattern, text)
    if not m or not m.group(1):
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def parse_label(html: str) -> dict:
    soup = BeautifulSoup(html, "lxml")
    sizes = [_clean(d.get_text()) for d in soup.select(".nutfactsservsize")]
    serving = next((s for s in sizes if s and s.lower() != "serving size"), "")
    text = _clean(soup.get_text(" "))
    name = ""
    if soup.title:
        name = _clean(soup.title.get_text()).split("Label -", 1)[-1].strip()
    return {
        "name": name,
        "serving": serving,
        "calories": _num(r"Calories per serving\s*([\d.]+)", text),
        "protein": _num(r"Protein\s*([\d.]+)\s*g", text),
        "carbs": _num(r"Total Carbohydrate\.?\s*([\d.]+)\s*g", text),
        "fat": _num(r"Total Fat\s*([\d.]+)\s*g", text),
        "fiber": _num(r"Dietary Fiber\s*([\d.]+)\s*g", text),
        "sugar": _num(r"Total Sugars\s*([\d.]+)\s*g", text),
        "sodium": _num(r"Sodium\s*([\d.]+)\s*mg", text),
    }


@app.get("/api/halls")
def halls():
    return [{"id": k, "name": v} for k, v in HALLS.items()]


@app.get("/api/menu")
async def menu(hall: str = Query("19"), date: str = Query(...)):
    if hall not in HALLS or not DATE_RE.match(date):
        raise HTTPException(400, "bad hall or date (use M/D/YYYY)")
    key = (hall, date)
    hit = _menu_cache.get(key)
    if hit and time.time() - hit[0] < MENU_TTL:
        return hit[1]
    try:
        r = await fetch("/", {"locationNum": hall, "dtdate": date})
    except httpx.HTTPError as e:
        if hit:
            return hit[1]
        raise HTTPException(502, f"UMD menu site didn't respond: {e}")
    data = parse_menu(r.text)
    data["hall"] = HALLS[hall]
    data["date"] = date
    _menu_cache[key] = (time.time(), data)
    return data


@app.get("/api/item")
async def item(rec: str):
    if not REC_RE.match(rec):
        raise HTTPException(400, "bad item id")
    if rec in _label_cache:
        return _label_cache[rec]
    async with _label_sem:
        try:
            r = await fetch("/label.aspx", {"RecNumAndPort": rec})
        except httpx.HTTPError as e:
            raise HTTPException(502, f"UMD label page didn't respond: {e}")
    data = parse_label(r.text)
    data["rec"] = rec
    if data["calories"] is not None:
        _label_cache[rec] = data
    return data


@app.get("/healthz")
def healthz():
    return {"ok": True}


STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
