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
    assert "Bald wenden" in dash  # 200 Tage gelagert, Intervall 90
    assert "Jetzt trinken" in dash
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
    assert "Bald wenden" not in client.get("/").text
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
    assert "Etikett-Erkennung ist aus" in client.get("/weine/neu").text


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
