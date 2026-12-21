import importlib
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("APP_PASSWORD", "geheim")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    import app.db
    import app.main
    importlib.reload(app.db)
    importlib.reload(app.main)
    with TestClient(app.main.app) as c:
        yield c


def login(c):
    r = c.post("/login", data={"password": "geheim"}, follow_redirects=False)
    assert r.status_code == 303


def create(c, **extra):
    data = {
        "name": "Kalkstein Riesling", "producer": "Weingut Test", "vintage": "2021",
        "country": "Deutschland", "region": "Pfalz", "color": "Weiß", "closure": "Naturkorken",
        "turn_interval_days": "90", "drink_from": "2022", "drink_until": str(date.today().year),
        "grape_name": ["Riesling"], "grape_percent": [""], "quantity": "3",
        "size_ml": "750", "price": "12,50", "location": "Keller", "position": "liegend",
        "stored_since": (date.today() - timedelta(days=200)).isoformat(),
    }
    data.update(extra)
    r = c.post("/weine/neu", data=data, follow_redirects=False)
    assert r.status_code == 303
    return int(r.headers["location"].rsplit("/", 1)[1])


def test_login_required(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"
    assert client.post("/login", data={"password": "falsch"}).status_code == 401
    login(client)
    assert client.get("/").status_code == 200


def test_create_and_dashboard(client):
    login(client)
    wine_id = create(client)
    page = client.get(f"/weine/{wine_id}").text
    assert "Kalkstein Riesling" in page and "3 Flaschen im Bestand" in page
    dash = client.get("/").text
    assert "Flaschen wenden" in dash  # 200 Tage gelagert, Intervall 90
    assert "Trinkfenster endet" in dash
    assert "37,50 €" in dash


def test_cuvee_filter_and_search(client):
    login(client)
    create(client)
    create(client, name="Grand Vin", color="Rot", closure="Schraubverschluss",
           grape_name=["Merlot", "Cabernet Sauvignon"], grape_percent=["60", "40"])
    page = client.get("/weine?cuvee=1").text
    assert "Grand Vin" in page and "Kalkstein" not in page
    assert "Merlot 60 %" in page
    page = client.get("/weine?q=Cabernet").text
    assert "Grand Vin" in page and "Kalkstein" not in page
    page = client.get("/weine?closure=Naturkorken&sort=vintage").text
    assert "Kalkstein" in page and "Grand Vin" not in page


def test_turn_drink_and_tasting(client):
    login(client)
    wine_id = create(client)
    client.post("/wenden", data={"wine_id": str(wine_id)})
    assert "Flaschen wenden" not in client.get("/").text
    import app.db as db
    with db.get_db() as conn:
        bottle_id = conn.execute("SELECT id FROM bottles WHERE wine_id = ?", (wine_id,)).fetchone()[0]
    client.post(f"/flaschen/{bottle_id}", data={"action": "getrunken", "rating": "4", "note": "Super"})
    page = client.get(f"/weine/{wine_id}").text
    assert "2 Flaschen im Bestand" in page and "Super" in page


def test_export_and_delete(client):
    login(client)
    wine_id = create(client)
    csv = client.get("/export.csv").text
    assert "Kalkstein Riesling" in csv and csv.count("\n") == 4
    client.post(f"/weine/{wine_id}/loeschen")
    assert client.get(f"/weine/{wine_id}").status_code == 404


def test_label_disabled_without_key(client):
    login(client)
    page = client.get("/weine/neu").text
    assert "Etikett erkennen" not in page and "Aus dem Chat einfügen" in page


def test_label_endpoint_with_mock(client, monkeypatch, tmp_path):
    import io
    from PIL import Image
    import app.main as main

    monkeypatch.setattr(main.label, "recognize",
                        lambda data, media, research: {"name": "Test", "grapes": []})
    buf = io.BytesIO()
    Image.new("RGB", (2000, 1500), "red").save(buf, "JPEG")
    login(client)
    r = client.post("/api/etikett", files={"photo": ("e.jpg", buf.getvalue(), "image/jpeg")},
                    data={"research": "0"})
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "Test"
    saved = tmp_path / "fotos" / body["photo"]
    assert saved.exists() and max(Image.open(saved).size) == 1600
    wine_id = create(client, label_photo=body["photo"])
    assert body["photo"] in client.get(f"/weine/{wine_id}").text


def test_card_shows_profile_color_and_tags(client):
    login(client)
    wine_id = create(client, color_pick="rubin:mittel", profile_body="4", profile_acid="9",
                     aroma=["brombeere", "gibt-es-nicht"], food=["Wild"],
                     food_extra="Flammkuchen, wild", occasion=["Festessen"],
                     purchase_date=(date.today() - timedelta(days=430)).isoformat())
    page = client.get(f"/weine/{wine_id}").text
    assert "mittleres Rubin" in page and "#941B33" in page
    assert "Körper mittel-plus" in page and "Säure keine Angabe" in page
    assert "Brombeere" in page and "gibt-es-nicht" not in page
    assert "Wild, Flammkuchen" in page  # Dublette "wild" fällt weg
    assert f"Wein ist {date.today().year - 2021} Jahre alt" in page
    assert "Seit 14 Monaten bei dir" in page
    # Bearbeiten ersetzt die Schlagworte, eigene Speisen bleiben wählbar
    form = client.get(f"/weine/{wine_id}/bearbeiten").text
    assert 'value="Flammkuchen" checked' in form
    client.post(f"/weine/{wine_id}/bearbeiten", data={"name": "Neu", "food": ["Fisch"]})
    page = client.get(f"/weine/{wine_id}").text
    assert "Fisch" in page and "Wild" not in page.split("<datalist")[0]


def test_tonight_filters_and_orders(client):
    login(client)
    year = date.today().year
    create(client, name="Wartet noch", drink_from=str(year + 3), drink_until="", food=["Wild"])
    create(client, name="Jetzt reif", drink_from="2020", drink_until=str(year + 3),
           food=["Wild"], occasion=["Festessen"])
    create(client, name="Nur zu Fisch", food=["Fisch"])
    top = client.get("/?speise=Wild").text.split("</form>")[1].split("hinweise")[0]
    assert top.index("Jetzt reif") < top.index("Wartet noch") and "Nur zu Fisch" not in top
    top = client.get("/?speise=Wild&anlass=Festessen").text.split("</form>")[1].split("hinweise")[0]
    assert "Jetzt reif" in top and "Wartet noch" not in top
    assert "Kein Wein im Bestand passt zu Pizza" in client.get("/?speise=Pizza").text


def test_library_view_is_remembered(client):
    login(client)
    create(client)
    assert 'id="stapel"' in client.get("/weine").text
    assert 'class="raster"' in client.get("/weine?ansicht=raster").text
    assert 'class="raster"' in client.get("/weine").text


def test_drink_from_card(client):
    login(client)
    wine_id, other = create(client), create(client, name="Anderer")
    import app.db as db
    with db.get_db() as conn:
        bottle, foreign = (conn.execute("SELECT id FROM bottles WHERE wine_id = ?", (w,)).fetchone()[0]
                           for w in (wine_id, other))
    url = f"/weine/{wine_id}/getrunken"
    client.post(url, data={"bottle_id": bottle, "rating": "5", "note": "Herrlich"})
    page = client.get(f"/weine/{wine_id}").text
    assert "2 Flaschen im Bestand" in page and "Herrlich" in page
    assert client.post(url, data={"bottle_id": bottle}).status_code == 404  # schon getrunken
    assert client.post(url, data={"bottle_id": foreign}).status_code == 404


def test_photo_from_plus_button(client):
    import io
    from PIL import Image

    login(client)
    buf = io.BytesIO()
    Image.new("RGB", (300, 400), "red").save(buf, "JPEG")
    name = client.post("/api/foto", files={"photo": ("e.jpg", buf.getvalue(), "image/jpeg")}).json()["photo"]
    assert f'value="{name}"' in client.get(f"/weine/neu?foto={name}").text
    assert "geheim.txt" not in client.get("/weine/neu?foto=../geheim.txt").text
    assert name in client.get(f"/weine/{create(client, label_photo=name)}").text


IMPORT = """Hier sind deine Weine:
```json
[{"name": "Beispiel Rot", "producer": "Château Test", "vintage": 2018, "country": "Frankreich",
  "color": "Rot", "sweetness": "trocken", "alcohol": 13.5, "closure": "Naturkorken",
  "grapes": [{"name": "Merlot", "percent": 70}, {"name": "Cabernet Sauvignon", "percent": 30}],
  "color_hue": "Rubin", "color_depth": "mittel", "profile_body": 4, "profile_tannin": 4,
  "aromas": ["Brombeere", "Schwarze Johannisbeere", "Einhornstaub"], "foods": ["Wild"],
  "occasions": ["Festessen"],
  "bottles": [{"quantity": 2, "price": 24.9, "location": "Keller"}, {"quantity": 1, "location": "Küche"}]},
 {"name": "Beispiel Weiß"}]
```
Viel Spaß!"""


def test_import_from_chat(client):
    login(client)
    page = client.post("/einfuegen", data={"daten": IMPORT}).text
    assert page.count("angelegt") == 2 and "Einhornstaub" in page
    card = client.get("/weine/1").text
    assert "3 Flaschen im Bestand" in card and "24,90 €" in card and "13,5 %" in card
    assert "Merlot 70 %" in card and "mittleres Rubin" in card
    assert "Schwarze Johannisbeere" in card and "Körper mittel-plus" in card
    # Noch einmal einfügen legt nichts doppelt an
    assert client.post("/einfuegen", data={"daten": IMPORT}).text.count("gibt es schon") == 2
    csv = client.get("/export.csv").text
    assert "mittleres Rubin" in csv and csv.count("\n") == 5


@pytest.mark.parametrize("text", ["", "hallo", '[{"name": "A"', '[{"name": "A"}, {"vintage": 2020}]', "[]"])
def test_import_errors_save_nothing(client, text):
    login(client)
    assert client.post("/einfuegen", data={"daten": text}).status_code == 400
    assert "0 Weine" in client.get("/weine?bestand=0").text


def test_upgrade_from_version_1(tmp_path, monkeypatch):
    """Eine Datenbank aus Version 1 bekommt die neuen Spalten, die Weine bleiben."""
    import sqlite3
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    import app.db as db
    importlib.reload(db)
    conn = sqlite3.connect(tmp_path / "wein.db")
    conn.executescript(db.SCHEMA)
    conn.execute("INSERT INTO wines (name) VALUES ('Alter Bestand')")
    conn.commit()
    conn.close()
    db.init_db()
    db.init_db()
    with db.get_db() as conn:
        row = conn.execute("SELECT * FROM wines").fetchone()
        assert row["name"] == "Alter Bestand" and row["profile_body"] is None


def image_bytes(mode="RGB", size=(300, 300), background="white", bottle=(120, 20, 180, 280)):
    import io
    from PIL import Image

    img = Image.new(mode, size, background)
    if bottle:
        img.paste("darkgreen", bottle)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def test_import_photo_from_link(client, monkeypatch):
    import json
    import app.bild as bild

    login(client)
    urls = []
    monkeypatch.setattr(bild, "download", lambda url: urls.append(url) or image_bytes())
    client.post("/einfuegen", data={"daten": '[{"name": "A"}]'})
    block = json.dumps([{"name": n, "photo_url": f"https://shop.example/{n}.png"} for n in "AB"])
    page = client.post("/einfuegen", data={"daten": block}).text
    assert page.count("Bild ergänzt") == 2 and "nicht geändert" not in page
    for wine_id in (1, 2):
        assert "/fotos/" in client.get(f"/weine/{wine_id}").text
    # Vorhandene Bilder bleiben und werden nicht noch einmal geladen
    assert "Bild ergänzt" not in client.post("/einfuegen", data={"daten": block}).text
    assert len(urls) == 2


def test_import_keeps_wine_when_photo_fails(client):
    login(client)
    page = client.post("/einfuegen", data={
        "daten": '[{"name": "A", "photo_url": "https://127.0.0.1/a.png"}]'}).text
    assert "angelegt" in page and "Ohne Bild" in page
    assert client.get("/weine/1").status_code == 200


@pytest.mark.parametrize("url", [
    "http://example.com/a.png", "file:///etc/passwd", "https://192.168.2.1/a.png",
    "https://[::1]/a.png", "https://localhost/a.png", "https://a:b/x.png", "kein link"])
def test_photo_link_only_public_https(url):
    import app.bild as bild
    with pytest.raises(bild.BildError):
        bild.check_url(url)


def test_prepare_photo():
    import app.bild as bild

    for data in (image_bytes(), image_bytes("RGBA", background=(0, 0, 0, 0))):
        img = bild.prepare(data)
        assert abs(img.width / img.height - 3 / 4) < 0.01 and img.getpixel((0, 0)) == (255, 255, 255)
        assert img.height < 300  # leerer Rand ist weg, die Flasche bleibt ganz
    dark = bild.prepare(image_bytes(background="black"))
    assert abs(dark.width / dark.height - 3 / 4) < 0.01 and dark.getpixel((0, 0)) == (0, 0, 0)
    # Kein einfarbiger Hintergrund: Bild bleibt, wie es ist
    assert bild.prepare(image_bytes(bottle=(0, 0, 150, 150))).size == (300, 300)
    for data in (b"<html>", image_bytes(bottle=None)):
        with pytest.raises(bild.BildError):
            bild.prepare(data)
