"""Wein-App: private Kellerverwaltung (FastAPI + SQLite)."""

from __future__ import annotations

import csv
import io
import os
import secrets
import uuid
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from PIL import Image, ImageOps
from starlette.middleware.sessions import SessionMiddleware

from . import label
from .db import PHOTO_DIR, get_db, init_db

BASE = Path(__file__).parent
APP_PASSWORD = os.environ.get("APP_PASSWORD", "")
SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

COLORS = ["Rot", "Weiß", "Rosé", "Schaumwein", "Süßwein", "Orange"]
SWEETNESS = ["trocken", "halbtrocken", "feinherb", "lieblich", "süß"]
CLOSURES = [
    "Naturkorken", "Presskorken", "Kunststoffkorken",
    "Schraubverschluss", "Glasverschluss", "Kronkorken",
]
CORK_CLOSURES = {"Naturkorken", "Presskorken"}
SIZES = [375, 500, 750, 1000, 1500, 3000]
SORTS = {
    "name": ("Name", "w.name COLLATE NOCASE"),
    "vintage": ("Jahrgang", "w.vintage IS NULL, w.vintage"),
    "stored": ("Lagerdauer", "first_stored IS NULL, first_stored"),
    "drink": ("Trinkfenster", "w.drink_until IS NULL, w.drink_until"),
    "price": ("Preis", "avg_price IS NULL, avg_price DESC"),
    "count": ("Anzahl", "in_stock DESC"),
    "added": ("Zuletzt erfasst", "w.id DESC"),
}



@asynccontextmanager
async def lifespan(_app):
    init_db()
    yield


app = FastAPI(title="Wein-App", docs_url=None, redoc_url=None, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")


# ---------------------------------------------------------------- Hilfsfunktionen

def today() -> date:
    return date.today()


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def storage_text(since: str | None) -> str:
    start = parse_date(since)
    if not start:
        return "–"
    days = (today() - start).days
    if days < 0:
        return "ab " + start.strftime("%d.%m.%Y")
    if days < 31:
        return f"{days} Tage"
    months = days // 30
    if months < 12:
        return f"{months} Monat" + ("e" if months != 1 else "")
    years, rest = divmod(months, 12)
    text = f"{years} Jahr" + ("e" if years != 1 else "")
    return text + (f" {rest} Mon." if rest else "")


def de_date(value: str | None) -> str:
    d = parse_date(value)
    return d.strftime("%d.%m.%Y") if d else "–"


def euro(value) -> str:
    if value is None:
        return "–"
    return f"{value:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


templates.env.filters["storage"] = storage_text
templates.env.filters["de_date"] = de_date
templates.env.filters["euro"] = euro


def turn_due(bottle, interval: int | None) -> date | None:
    """Datum, an dem die Flasche das nächste Mal gewendet werden sollte."""
    if not interval or bottle["status"] != "im_bestand" or bottle["position"] != "liegend":
        return None
    base = parse_date(bottle["last_turned"]) or parse_date(bottle["stored_since"])
    return (base or today()) + timedelta(days=interval)


def drink_state(wine) -> str | None:
    year = today().year
    frm, until = wine["drink_from"], wine["drink_until"]
    if until and year > until:
        return "drüber"
    if until and year == until:
        return "jetzt"
    if frm and year < frm:
        return "warten"
    if frm or until:
        return "bereit"
    return None


def to_int(value: str | None) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except ValueError:
        return None


def to_float(value: str | None) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(str(value).replace(",", "."))
    except ValueError:
        return None


def clean(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def save_photo(upload: UploadFile | None) -> str | None:
    if not upload or not upload.filename:
        return None
    data = upload.file.read()
    if not data:
        return None
    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img).convert("RGB")
    except Exception as exc:  # noqa: BLE001 - ungültige Datei
        raise HTTPException(400, "Foto konnte nicht gelesen werden.") from exc
    img.thumbnail((1600, 1600))
    name = f"{uuid.uuid4().hex}.jpg"
    img.save(PHOTO_DIR / name, "JPEG", quality=82)
    return name


def all_options(conn):
    return {
        "colors": COLORS,
        "sweetness": SWEETNESS,
        "closures": CLOSURES,
        "sizes": SIZES,
        "grapes": [r["name"] for r in conn.execute("SELECT name FROM grapes ORDER BY name")],
        "countries": [r[0] for r in conn.execute(
            "SELECT DISTINCT country FROM wines WHERE country IS NOT NULL ORDER BY country")],
        "regions": [r[0] for r in conn.execute(
            "SELECT DISTINCT region FROM wines WHERE region IS NOT NULL ORDER BY region")],
        "locations": [r[0] for r in conn.execute(
            "SELECT DISTINCT location FROM bottles WHERE location IS NOT NULL ORDER BY location")],
        "merchants": [r[0] for r in conn.execute(
            "SELECT DISTINCT merchant FROM bottles WHERE merchant IS NOT NULL ORDER BY merchant")],
        "label_enabled": label.is_enabled(),
    }


def grapes_for(conn, wine_id: int):
    return conn.execute(
        """SELECT g.name, wg.percent FROM wine_grapes wg JOIN grapes g ON g.id = wg.grape_id
           WHERE wg.wine_id = ? ORDER BY wg.percent DESC NULLS LAST, g.name""",
        (wine_id,),
    ).fetchall()


def save_grapes(conn, wine_id: int, names: list[str], percents: list[str]) -> None:
    conn.execute("DELETE FROM wine_grapes WHERE wine_id = ?", (wine_id,))
    for name, pct in zip(names, percents):
        name = (name or "").strip()
        if not name:
            continue
        conn.execute("INSERT OR IGNORE INTO grapes(name) VALUES (?)", (name,))
        grape_id = conn.execute(
            "SELECT id FROM grapes WHERE name = ? COLLATE NOCASE", (name,)
        ).fetchone()[0]
        conn.execute(
            "INSERT OR REPLACE INTO wine_grapes(wine_id, grape_id, percent) VALUES (?,?,?)",
            (wine_id, grape_id, to_float(pct)),
        )


# ---------------------------------------------------------------- Login

PUBLIC_PATHS = ("/login", "/static", "/manifest.webmanifest", "/sw.js")


@app.middleware("http")
async def require_login(request: Request, call_next):
    path = request.url.path
    if APP_PASSWORD and not path.startswith(PUBLIC_PATHS):
        if not request.session.get("ok"):
            if path.startswith("/api/"):
                return JSONResponse({"error": "Nicht angemeldet"}, status_code=401)
            return RedirectResponse("/login", status_code=303)
    return await call_next(request)


# Muss nach require_login stehen, damit die Session außen liegt und dort verfügbar ist.
app.add_middleware(
    SessionMiddleware, secret_key=SECRET_KEY, max_age=60 * 60 * 24 * 90, same_site="lax"
)


@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    return templates.TemplateResponse(request, "login.html", {"error": None})


@app.post("/login")
def login(request: Request, password: str = Form(...)):
    if APP_PASSWORD and secrets.compare_digest(password, APP_PASSWORD):
        request.session["ok"] = True
        return RedirectResponse("/", status_code=303)
    return templates.TemplateResponse(
        request, "login.html", {"error": "Passwort falsch."}, status_code=401
    )


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(BASE / "static" / "manifest.webmanifest",
                        media_type="application/manifest+json")


@app.get("/sw.js")
def service_worker():
    return FileResponse(BASE / "static" / "sw.js", media_type="text/javascript")


@app.get("/fotos/{name}")
def photo(name: str):
    path = (PHOTO_DIR / name).resolve()
    if path.parent != PHOTO_DIR.resolve() or not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "private, max-age=31536000"})


# ---------------------------------------------------------------- Übersicht

@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    with get_db() as conn:
        stats = conn.execute(
            """SELECT COUNT(*) AS bottles, COUNT(DISTINCT wine_id) AS wines,
                      SUM(price) AS value, SUM(size_ml) / 1000.0 AS liters
               FROM bottles WHERE status = 'im_bestand'"""
        ).fetchone()

        def breakdown(expr: str, join: str = "") -> list:
            return conn.execute(
                f"""SELECT COALESCE({expr}, 'ohne Angabe') AS label, COUNT(*) AS n
                    FROM bottles b JOIN wines w ON w.id = b.wine_id {join}
                    WHERE b.status = 'im_bestand' GROUP BY label ORDER BY n DESC"""
            ).fetchall()

        by_color = breakdown("w.color")
        by_country = breakdown("w.country")
        by_closure = breakdown("w.closure")
        by_location = breakdown("b.location")
        by_grape = conn.execute(
            """SELECT g.name AS label, COUNT(*) AS n FROM bottles b
               JOIN wine_grapes wg ON wg.wine_id = b.wine_id
               JOIN grapes g ON g.id = wg.grape_id
               WHERE b.status = 'im_bestand' GROUP BY g.name ORDER BY n DESC LIMIT 10"""
        ).fetchall()

        rows = conn.execute(
            """SELECT b.*, w.name, w.producer, w.vintage, w.turn_interval_days, w.closure
               FROM bottles b JOIN wines w ON w.id = b.wine_id
               WHERE b.status = 'im_bestand'"""
        ).fetchall()
        turn = {}
        for b in rows:
            due = turn_due(b, b["turn_interval_days"])
            if due and due <= today() + timedelta(days=7):
                entry = turn.setdefault(b["wine_id"], {"wine": b, "count": 0, "due": due})
                entry["count"] += 1
                entry["due"] = min(entry["due"], due)
        turn_list = sorted(turn.values(), key=lambda e: e["due"])

        wines = conn.execute(
            """SELECT w.*, COUNT(b.id) AS in_stock FROM wines w
               JOIN bottles b ON b.wine_id = w.id AND b.status = 'im_bestand'
               WHERE w.drink_from IS NOT NULL OR w.drink_until IS NOT NULL
               GROUP BY w.id"""
        ).fetchall()
        drink_now = [w for w in wines if drink_state(w) in ("jetzt", "drüber")]
        drink_now.sort(key=lambda w: w["drink_until"] or 9999)

        standing_cork = conn.execute(
            """SELECT w.id, w.name, w.vintage, COUNT(*) AS n FROM bottles b
               JOIN wines w ON w.id = b.wine_id
               WHERE b.status = 'im_bestand' AND b.position = 'stehend'
                 AND w.closure IN ('Naturkorken', 'Presskorken')
               GROUP BY w.id"""
        ).fetchall()

        recent = conn.execute(
            """SELECT t.*, w.name, w.vintage FROM tastings t JOIN wines w ON w.id = t.wine_id
               ORDER BY t.date DESC, t.id DESC LIMIT 5"""
        ).fetchall()

    return templates.TemplateResponse(request, "dashboard.html", {
        "stats": stats, "by_color": by_color, "by_country": by_country,
        "by_grape": by_grape, "by_closure": by_closure, "by_location": by_location,
        "turn_list": turn_list, "drink_now": drink_now, "standing_cork": standing_cork,
        "recent": recent, "today": today(),
    })


# ---------------------------------------------------------------- Weinliste

@app.get("/weine", response_class=HTMLResponse)
def wine_list(
    request: Request,
    q: str = "", color: str = "", country: str = "", grape: str = "", closure: str = "",
    location: str = "", cuvee: str = "", bestand: str = "1", sort: str = "name",
    vintage_from: str = "", vintage_to: str = "",
):
    where, params = [], []
    if q:
        where.append("""(w.name LIKE ? OR w.producer LIKE ? OR w.region LIKE ?
                         OR w.appellation LIKE ? OR w.notes LIKE ?
                         OR EXISTS (SELECT 1 FROM wine_grapes wg JOIN grapes g ON g.id = wg.grape_id
                                    WHERE wg.wine_id = w.id AND g.name LIKE ?))""")
        params += [f"%{q}%"] * 6
    for col, val in (("w.color", color), ("w.country", country), ("w.closure", closure)):
        if val:
            where.append(f"{col} = ?")
            params.append(val)
    if grape:
        where.append("""EXISTS (SELECT 1 FROM wine_grapes wg JOIN grapes g ON g.id = wg.grape_id
                                WHERE wg.wine_id = w.id AND g.name = ?)""")
        params.append(grape)
    if location:
        where.append("""EXISTS (SELECT 1 FROM bottles b2 WHERE b2.wine_id = w.id
                                AND b2.status = 'im_bestand' AND b2.location = ?)""")
        params.append(location)
    if cuvee == "1":
        where.append("(SELECT COUNT(*) FROM wine_grapes wg WHERE wg.wine_id = w.id) > 1")
    elif cuvee == "0":
        where.append("(SELECT COUNT(*) FROM wine_grapes wg WHERE wg.wine_id = w.id) = 1")
    if to_int(vintage_from):
        where.append("w.vintage >= ?")
        params.append(to_int(vintage_from))
    if to_int(vintage_to):
        where.append("w.vintage <= ?")
        params.append(to_int(vintage_to))
    having = "HAVING in_stock > 0" if bestand == "1" else ""
    order = SORTS.get(sort, SORTS["name"])[1]
    sql = f"""
        SELECT w.*,
               SUM(b.status = 'im_bestand') AS in_stock,
               COUNT(b.id) AS total,
               MIN(CASE WHEN b.status = 'im_bestand' THEN b.stored_since END) AS first_stored,
               AVG(b.price) AS avg_price,
               GROUP_CONCAT(DISTINCT CASE WHEN b.status = 'im_bestand' THEN b.location END) AS locations
        FROM wines w LEFT JOIN bottles b ON b.wine_id = w.id
        {"WHERE " + " AND ".join(where) if where else ""}
        GROUP BY w.id {having} ORDER BY {order}, w.name COLLATE NOCASE
    """
    with get_db() as conn:
        wines = conn.execute(sql, params).fetchall()
        grapes = {w["id"]: grapes_for(conn, w["id"]) for w in wines}
        bottles = {}
        for w in wines:
            bottles[w["id"]] = conn.execute(
                "SELECT * FROM bottles WHERE wine_id = ? AND status = 'im_bestand'", (w["id"],)
            ).fetchall()
        options = all_options(conn)

    turn_flags = {}
    for w in wines:
        dues = [turn_due(b, w["turn_interval_days"]) for b in bottles[w["id"]]]
        dues = [d for d in dues if d]
        turn_flags[w["id"]] = min(dues) <= today() if dues else False

    filters = dict(q=q, color=color, country=country, grape=grape, closure=closure,
                   location=location, cuvee=cuvee, bestand=bestand, sort=sort,
                   vintage_from=vintage_from, vintage_to=vintage_to)
    active = sum(1 for k, v in filters.items()
                 if v and k not in ("sort", "bestand", "q")) + (bestand != "1")
    return templates.TemplateResponse(request, "list.html", {
        "wines": wines, "grapes": grapes, "turn_flags": turn_flags,
        "drink_state": drink_state, "filters": filters, "active": active,
        "sorts": SORTS, "o": options,
        "total_bottles": sum(w["in_stock"] or 0 for w in wines),
    })


# ---------------------------------------------------------------- Wein anlegen / bearbeiten

def wine_form_values(form) -> dict:
    color = clean(form.get("color"))
    closure = clean(form.get("closure"))
    return {
        "name": clean(form.get("name")) or "Unbenannter Wein",
        "producer": clean(form.get("producer")),
        "vintage": to_int(form.get("vintage")),
        "country": clean(form.get("country")),
        "region": clean(form.get("region")),
        "appellation": clean(form.get("appellation")),
        "color": color if color in COLORS else None,
        "sweetness": clean(form.get("sweetness")),
        "alcohol": to_float(form.get("alcohol")),
        "closure": closure if closure in CLOSURES else None,
        "drink_from": to_int(form.get("drink_from")),
        "drink_until": to_int(form.get("drink_until")),
        "turn_interval_days": to_int(form.get("turn_interval_days")),
        "notes": clean(form.get("notes")),
    }


@app.get("/weine/neu", response_class=HTMLResponse)
def new_wine(request: Request):
    with get_db() as conn:
        options = all_options(conn)
    return templates.TemplateResponse(request, "wine_form.html", {
        "wine": None, "grapes": [], "o": options, "today": today().isoformat(),
    })


@app.post("/weine/neu")
async def create_wine(request: Request, photo: UploadFile | None = File(None)):
    form = await request.form()
    values = wine_form_values(form)
    values["photo"] = save_photo(photo) or clean(form.get("label_photo"))
    quantity = max(0, min(to_int(form.get("quantity")) or 1, 500))
    with get_db() as conn:
        cols = ", ".join(values)
        cur = conn.execute(
            f"INSERT INTO wines ({cols}) VALUES ({', '.join('?' * len(values))})",
            list(values.values()),
        )
        wine_id = cur.lastrowid
        save_grapes(conn, wine_id, form.getlist("grape_name"), form.getlist("grape_percent"))
        add_bottles(conn, wine_id, quantity, form)
    return RedirectResponse(f"/weine/{wine_id}", status_code=303)


def add_bottles(conn, wine_id: int, quantity: int, form) -> None:
    stored = clean(form.get("stored_since")) or today().isoformat()
    row = (
        wine_id,
        to_int(form.get("size_ml")) or 750,
        clean(form.get("purchase_date")),
        to_float(form.get("price")),
        clean(form.get("merchant")),
        stored,
        clean(form.get("position")) or "liegend",
        clean(form.get("location")),
    )
    conn.executemany(
        """INSERT INTO bottles (wine_id, size_ml, purchase_date, price, merchant,
                                stored_since, position, location)
           VALUES (?,?,?,?,?,?,?,?)""",
        [row] * quantity,
    )


def load_wine(conn, wine_id: int):
    wine = conn.execute("SELECT * FROM wines WHERE id = ?", (wine_id,)).fetchone()
    if not wine:
        raise HTTPException(404, "Wein nicht gefunden")
    return wine


@app.get("/weine/{wine_id}", response_class=HTMLResponse)
def wine_detail(request: Request, wine_id: int):
    with get_db() as conn:
        wine = load_wine(conn, wine_id)
        grapes = grapes_for(conn, wine_id)
        bottles = conn.execute(
            """SELECT * FROM bottles WHERE wine_id = ?
               ORDER BY status = 'im_bestand' DESC, location, id""",
            (wine_id,),
        ).fetchall()
        tastings = conn.execute(
            "SELECT * FROM tastings WHERE wine_id = ? ORDER BY date DESC, id DESC", (wine_id,)
        ).fetchall()
        options = all_options(conn)
    in_stock = [b for b in bottles if b["status"] == "im_bestand"]
    dues = {b["id"]: turn_due(b, wine["turn_interval_days"]) for b in in_stock}
    return templates.TemplateResponse(request, "wine_detail.html", {
        "wine": wine, "grapes": grapes, "bottles": bottles, "in_stock": in_stock,
        "tastings": tastings, "dues": dues, "today": today(), "o": options,
        "drink": drink_state(wine), "cork": wine["closure"] in CORK_CLOSURES,
    })


@app.get("/weine/{wine_id}/bearbeiten", response_class=HTMLResponse)
def edit_wine(request: Request, wine_id: int):
    with get_db() as conn:
        wine = load_wine(conn, wine_id)
        grapes = grapes_for(conn, wine_id)
        options = all_options(conn)
    return templates.TemplateResponse(request, "wine_form.html", {
        "wine": wine, "grapes": grapes, "o": options, "today": today().isoformat(),
    })


@app.post("/weine/{wine_id}/bearbeiten")
async def update_wine(request: Request, wine_id: int, photo: UploadFile | None = File(None)):
    form = await request.form()
    values = wine_form_values(form)
    new_photo = save_photo(photo) or clean(form.get("label_photo"))
    if new_photo:
        values["photo"] = new_photo
    with get_db() as conn:
        load_wine(conn, wine_id)
        sets = ", ".join(f"{k} = ?" for k in values)
        conn.execute(
            f"UPDATE wines SET {sets}, updated_at = date('now') WHERE id = ?",
            [*values.values(), wine_id],
        )
        save_grapes(conn, wine_id, form.getlist("grape_name"), form.getlist("grape_percent"))
    return RedirectResponse(f"/weine/{wine_id}", status_code=303)


@app.post("/weine/{wine_id}/loeschen")
def delete_wine(wine_id: int):
    with get_db() as conn:
        conn.execute("DELETE FROM wines WHERE id = ?", (wine_id,))
    return RedirectResponse("/weine", status_code=303)


# ---------------------------------------------------------------- Flaschen

@app.post("/weine/{wine_id}/flaschen")
async def add_more_bottles(request: Request, wine_id: int):
    form = await request.form()
    quantity = max(1, min(to_int(form.get("quantity")) or 1, 500))
    with get_db() as conn:
        load_wine(conn, wine_id)
        add_bottles(conn, wine_id, quantity, form)
    return RedirectResponse(f"/weine/{wine_id}", status_code=303)


@app.post("/weine/{wine_id}/wenden")
def turn_all(wine_id: int):
    with get_db() as conn:
        conn.execute(
            """UPDATE bottles SET last_turned = ? WHERE wine_id = ?
               AND status = 'im_bestand' AND position = 'liegend'""",
            (today().isoformat(), wine_id),
        )
    return RedirectResponse(f"/weine/{wine_id}", status_code=303)


@app.post("/wenden")
async def turn_many(request: Request):
    form = await request.form()
    ids = [to_int(i) for i in form.getlist("wine_id") if to_int(i)]
    with get_db() as conn:
        for wine_id in ids:
            conn.execute(
                """UPDATE bottles SET last_turned = ? WHERE wine_id = ?
                   AND status = 'im_bestand' AND position = 'liegend'""",
                (today().isoformat(), wine_id),
            )
    return RedirectResponse("/", status_code=303)


@app.post("/flaschen/{bottle_id}")
async def update_bottle(request: Request, bottle_id: int):
    form = await request.form()
    action = form.get("action")
    with get_db() as conn:
        bottle = conn.execute("SELECT * FROM bottles WHERE id = ?", (bottle_id,)).fetchone()
        if not bottle:
            raise HTTPException(404)
        wine_id = bottle["wine_id"]
        if action == "wenden":
            conn.execute("UPDATE bottles SET last_turned = ? WHERE id = ?",
                         (today().isoformat(), bottle_id))
        elif action == "speichern":
            conn.execute(
                """UPDATE bottles SET location = ?, position = ?, size_ml = ?, price = ?,
                          merchant = ?, purchase_date = ?, stored_since = ? WHERE id = ?""",
                (clean(form.get("location")), clean(form.get("position")) or "liegend",
                 to_int(form.get("size_ml")) or 750, to_float(form.get("price")),
                 clean(form.get("merchant")), clean(form.get("purchase_date")),
                 clean(form.get("stored_since")), bottle_id),
            )
        elif action in ("getrunken", "verschenkt"):
            conn.execute(
                "UPDATE bottles SET status = ?, removed_at = ? WHERE id = ?",
                ("getrunken" if action == "getrunken" else "verschenkt",
                 clean(form.get("date")) or today().isoformat(), bottle_id),
            )
            if action == "getrunken" and (form.get("rating") or form.get("note")):
                conn.execute(
                    """INSERT INTO tastings (wine_id, bottle_id, date, rating, occasion, food, note)
                       VALUES (?,?,?,?,?,?,?)""",
                    (wine_id, bottle_id, clean(form.get("date")) or today().isoformat(),
                     to_int(form.get("rating")), clean(form.get("occasion")),
                     clean(form.get("food")), clean(form.get("note"))),
                )
        elif action == "zurueck":
            conn.execute(
                "UPDATE bottles SET status = 'im_bestand', removed_at = NULL WHERE id = ?",
                (bottle_id,),
            )
        elif action == "loeschen":
            conn.execute("DELETE FROM bottles WHERE id = ?", (bottle_id,))
    return RedirectResponse(f"/weine/{wine_id}", status_code=303)


@app.post("/verkostungen/{tasting_id}/loeschen")
def delete_tasting(tasting_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT wine_id FROM tastings WHERE id = ?", (tasting_id,)).fetchone()
        if not row:
            raise HTTPException(404)
        conn.execute("DELETE FROM tastings WHERE id = ?", (tasting_id,))
    return RedirectResponse(f"/weine/{row['wine_id']}", status_code=303)


# ---------------------------------------------------------------- Etikett-Erkennung

@app.post("/api/etikett")
async def recognize_label(photo: UploadFile = File(...), research: str = Form("0")):
    data = await photo.read()
    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img).convert("RGB")
    except Exception:  # noqa: BLE001
        return JSONResponse({"error": "Foto konnte nicht gelesen werden."}, status_code=400)
    # Foto für den Wein speichern und eine kleinere Kopie an Claude schicken
    stored = img.copy()
    stored.thumbnail((1600, 1600))
    name = f"{uuid.uuid4().hex}.jpg"
    stored.save(PHOTO_DIR / name, "JPEG", quality=82)
    img.thumbnail((1200, 1200))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    try:
        result = label.recognize(buf.getvalue(), "image/jpeg", research == "1")
    except label.LabelError as exc:
        return JSONResponse({"error": str(exc), "photo": name}, status_code=502)
    result["photo"] = name
    return result


# ---------------------------------------------------------------- Export

@app.get("/export.csv")
def export_csv():
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";")
    writer.writerow([
        "Flasche-ID", "Wein-ID", "Name", "Weingut", "Jahrgang", "Land", "Region",
        "Appellation", "Farbe", "Geschmack", "Alkohol", "Verschluss", "Rebsorten",
        "Trinken ab", "Trinken bis", "Größe ml", "Preis", "Händler", "Kaufdatum",
        "Eingelagert seit", "Zuletzt gewendet", "Lage", "Standort", "Status", "Entnommen am",
    ])
    with get_db() as conn:
        rows = conn.execute(
            """SELECT b.*, w.* , b.id AS bottle_id FROM bottles b
               JOIN wines w ON w.id = b.wine_id ORDER BY w.name, b.id"""
        ).fetchall()
        grape_text = {}
        for r in rows:
            if r["wine_id"] not in grape_text:
                grape_text[r["wine_id"]] = ", ".join(
                    g["name"] + (f" {g['percent']:g}%" if g["percent"] else "")
                    for g in grapes_for(conn, r["wine_id"])
                )
    for r in rows:
        writer.writerow([
            r["bottle_id"], r["wine_id"], r["name"], r["producer"], r["vintage"], r["country"],
            r["region"], r["appellation"], r["color"], r["sweetness"], r["alcohol"],
            r["closure"], grape_text[r["wine_id"]], r["drink_from"], r["drink_until"],
            r["size_ml"], r["price"], r["merchant"], r["purchase_date"], r["stored_since"],
            r["last_turned"], r["position"], r["location"], r["status"], r["removed_at"],
        ])
    data = "\ufeff" + out.getvalue()  # BOM, damit Excel Umlaute richtig anzeigt
    return StreamingResponse(
        iter([data]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="weine-{today()}.csv"'},
    )
