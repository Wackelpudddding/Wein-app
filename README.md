# Weinkeller

Private Web-App für den eigenen Weinbestand. Läuft im Browser am PC und am Handy (als App auf dem Startbildschirm installierbar) und ist für den Betrieb auf einem UGREEN-NAS mit Docker gebaut.

## Funktionen

- **Heute:** „Was trinke ich heute?“ filtert den Bestand nach Speise und Anlass, trinkreife Weine zuerst. Darunter Hinweise (Flaschen wenden, Trinkfenster endet, Korken stehend gelagert) und „Keller in Zahlen“.
- **Bibliothek:** am Handy als Kartenstapel zum Wischen oder als Raster mit Fotos, am PC zweispaltig mit Liste und Karteikarte. Suchen, filtern (Farbe, Land, Rebsorte, Cuvée, Verschluss, Standort, Jahrgang) und sortieren.
- **Karteikarte:** Foto, Herkunft, echte Weinfarbe, Fakten, Rebsorten mit Anteil, Alter, Besitzdauer, Preis, Trinkfenster, Geschmacksprofil als Fünfeck, Aromen mit Icons, Speisen, Anlässe, Notizen und Verkostungen.
- **Neuer Wein:** das Plus öffnet am Handy sofort die Kamera, danach das Formular. Wer das Foto abbricht, landet ohne Foto im Formular.
- **Aus dem Chat einfügen:** Weindaten, die Claude im Chat erstellt, als Block einfügen. Kein API-Schlüssel nötig (Format siehe unten).
- **Flaschen einzeln:** Größe, Preis, Händler, Kaufdatum, Standort, Lage und Wende-Erinnerung. „Flasche getrunken“ geht direkt auf der Karte, mit Sternen und Notiz.
- **Export:** gesamter Bestand als CSV (öffnet in Excel).
- **Etikett-Erkennung (optional):** nur mit API-Schlüssel. Sie füllt bisher Name, Herkunft, Rebsorten und Trinkfenster vor, noch nicht Profil, Farbe und Aromen.

Später geplant: Weinschrank mit Fächern als grafische Ansicht.

## Weindaten aus dem Chat

Unter „Aus dem Chat einfügen“ (`/einfuegen`) nimmt die App einen JSON-Block mit einem oder mehreren Weinen an. Pflicht ist nur `name`. Weine, die es mit gleichem Namen, Weingut und Jahrgang schon gibt, bleiben unverändert, nur ein fehlendes Bild wird ergänzt.

```json
[
  {
    "name": "Château Beispiel", "producer": "Domaine Muster", "vintage": 2018,
    "country": "Frankreich", "region": "Bordeaux", "appellation": "",
    "color": "Rot", "sweetness": "trocken", "alcohol": 13.5, "closure": "Naturkorken",
    "grapes": [{"name": "Merlot", "percent": 70}, {"name": "Cabernet Sauvignon", "percent": 30}],
    "drink_from": 2024, "drink_until": 2030, "turn_interval_days": 90,
    "color_hue": "rubin", "color_depth": "mittel",
    "profile_body": 4, "profile_sweet": 1, "profile_tannin": 4, "profile_acid": 3, "profile_alcohol": 4,
    "aromas": ["Brombeere", "Kirsche", "Zedernholz", "Vanille"],
    "foods": ["Wild", "Käse"], "occasions": ["Festessen"],
    "notes": "", "photo_url": "https://www.example.com/flasche.png",
    "bottles": [{"quantity": 3, "price": 24.9, "purchase_date": "2025-10-10", "merchant": "",
                 "location": "Keller", "position": "liegend", "size_ml": 750}]
  }
]
```

- `color`: Rot, Weiß, Rosé, Schaumwein, Süßwein, Orange
- `sweetness`: trocken, halbtrocken, feinherb, lieblich, süß
- `closure`: Naturkorken, Presskorken, Kunststoffkorken, Schraubverschluss, Glasverschluss, Kronkorken
- `color_hue`: zitronengelb, goldgelb, bernstein, rosa, lachs, orange, purpur, rubin, granat, ziegelrot
- `color_depth`: blass, mittel, tief
- `profile_*`: 1 (niedrig) bis 5 (hoch)
- `aromas`: Namen aus der festen Liste in [`app/karte.py`](app/karte.py)
- `photo_url`: Link (https) auf ein Flaschenbild. Die App lädt es einmal herunter und speichert es bei den Fotos. Flaschen vor einfarbigem Hintergrund setzt sie ganz und mittig ins Bild, transparente Bilder auf Weiß. Fehlt einem vorhandenen Wein das Bild, wird es ergänzt, ein vorhandenes Bild bleibt.
- `foods` und `occasions`: feste Listen ebenfalls in `app/karte.py`, eigene Begriffe sind erlaubt

## Auf dem UGREEN-NAS installieren

Die App läuft in einem einzelnen Docker-Container, ein zweiter kleiner Container hält sie aktuell. Alle Daten (Datenbank und Fotos) liegen in einem Ordner `data` neben der `docker-compose.yml`.

1. In UGOS Pro im App Center die App **Docker** installieren, falls noch nicht vorhanden.
2. Im Dateimanager einen Ordner anlegen, z. B. `docker/wein-app`. Liegt eine SSD im NAS, den Ordner am besten dort anlegen. Dann bleiben die HDDs bei Nutzung der App ganz in Ruhe.
3. In Docker unter **Projekte** ein neues Projekt anlegen, als Pfad den Ordner aus Schritt 2 wählen und den Inhalt von [`docker-compose.yml`](docker-compose.yml) einfügen.
4. Die Werte setzen. Entweder direkt in der Compose-Datei statt der `${…}`-Platzhalter oder als `.env`-Datei im selben Ordner (Vorlage: [`.env.example`](.env.example)):
   - `APP_PASSWORD`: dein Passwort für die App.
   - `SECRET_KEY`: eine lange Zufallszeichenfolge (mindestens 32 Zeichen).
   - `ANTHROPIC_API_KEY`: optional, für die Etikett-Erkennung (siehe unten).

   **Achtung bei `$`:** Docker Compose hält Text nach einem `$` für eine Variable und lässt ihn weg. Erkennbar ist das an Meldungen wie `The "S" variable is not set`. Das Passwort in der App ist dann ein anderes als das eingetragene. Am einfachsten nur Buchstaben und Ziffern verwenden. Sonst gilt:
   - in der `.env`-Datei den Wert in einfache Anführungszeichen setzen: `APP_PASSWORD='mein$passwort'`
   - direkt in der Compose-Datei zusätzlich jedes `$` verdoppeln: `APP_PASSWORD: 'mein$$passwort'`
5. Projekt starten. Die App ist dann unter `http://<IP-des-NAS>:8080` erreichbar.

Das Image wird bei jedem Push auf `main` automatisch für Intel/AMD (`amd64`) und ARM (`arm64`) gebaut und unter `ghcr.io/wackelpudddding/wein-app:latest` veröffentlicht. Updates holt sich das NAS von selbst, siehe nächster Abschnitt.

### Automatische Updates

In der `docker-compose.yml` ist neben der App ein zweiter kleiner Container eingetragen: **Watchtower** (`wein-app-watchtower`). Er schaut jede Nacht um 03:17 Uhr nach, ob es ein neues Image der Wein-App gibt. Wenn ja, lädt er es, startet die App damit neu (kurze Unterbrechung) und löscht das alte Image. Einstellungen und der Ordner `data` bleiben erhalten.

- **Bestehende Installation umstellen:** Projekt in Docker öffnen, den Inhalt der `docker-compose.yml` durch die neue Fassung ersetzen und das Projekt neu bereitstellen. Werte, die direkt in der Compose-Datei stehen (Passwort, `SECRET_KEY`, API-Schlüssel), vorher notieren und wieder eintragen. Eine `.env`-Datei bleibt, wie sie ist.
- **Nur die Wein-App:** Watchtower aktualisiert ausschließlich Container mit dem Label `com.centurylinklabs.watchtower.enable: "true"`. Das trägt hier nur die Wein-App. Haben andere Container auf dem NAS dieses Label, werden sie ebenfalls aktualisiert.
- **Uhrzeit ändern:** `WATCHTOWER_SCHEDULE` anpassen (Sekunde Minute Stunde Tag Monat Wochentag), z. B. `"0 30 18 * * *"` für täglich 18:30 Uhr. Ist das NAS zu dieser Zeit aus, wird die Prüfung nicht nachgeholt, sondern läuft am nächsten Tag.
- **Sofort aktualisieren:** in Docker das Image neu ziehen und das Projekt neu bereitstellen.
- **Zugriffsrechte:** Um Container neu starten zu können, braucht Watchtower Zugriff auf den Docker-Socket und damit technisch auf das gesamte Docker des NAS. Die Beschränkung auf die Wein-App ist eine Einstellung, keine technische Sperre. Wer das nicht möchte, löscht den Block `watchtower` und aktualisiert von Hand.
- **Watchtower selbst** hat eine feste Version und aktualisiert sich nicht. Für eine neuere die Versionsnummer in der Compose-Datei ändern ([Versionen](https://github.com/nicholas-fedor/watchtower/releases)). Verwendet wird die gepflegte Weiterführung, weil das ursprüngliche `containrrr/watchtower` eingestellt ist.

### Am Handy als App

Seite im Browser öffnen, anmelden, dann „Zum Startbildschirm hinzufügen“ (iPhone: Teilen-Menü in Safari, Android: Menü in Chrome).

### Zugriff von unterwegs

UGREENlink deckt laut UGREEN Dateien und die UGOS-eigenen Apps ab, nicht eigene Docker-Container. Empfohlen ist **Tailscale**: als Container auf dem NAS und als App auf dem Handy. Dann ist die App auch unterwegs unter `http://<Tailscale-Name-des-NAS>:8080` erreichbar, ohne Portfreigabe am Router. Die App bitte **nicht** per Portfreigabe offen ins Internet stellen.

### Festplatten schlafen lassen

- Beide Container schreiben im Leerlauf nichts: kein Zugriffs-Log, kein Healthcheck, Container-Logs sind abgeschaltet (`logging: none`).
- Watchtower prüft nur einmal pro Nacht. Liegt Docker auf den HDDs, können sie dabei kurz anlaufen.
- Erinnerungen werden beim Öffnen der App berechnet, nicht von einem Hintergrunddienst.
- Liegen Docker und der `data`-Ordner auf einer SSD, werden die HDDs gar nicht geweckt.

### Sicherung

Es reicht, den Ordner `data` zu sichern (z. B. per UGOS-Backup). Darin liegen `wein.db` und der Ordner `fotos`.

## Etikett-Erkennung mit Claude

1. In der [Anthropic-Konsole](https://console.anthropic.com/) ein Konto anlegen, Guthaben aufladen und einen API-Schlüssel erstellen.
2. In der Konsole ein monatliches Ausgabelimit setzen.
3. Den Schlüssel als `ANTHROPIC_API_KEY` im Docker-Projekt eintragen und das Projekt neu starten.

Standardmodell ist `claude-opus-5-5` mit niedrigem Denkaufwand. Mit `CLAUDE_MODEL=claude-haiku-5-5` wird es deutlich günstiger, erkennt schwierige Etiketten aber eventuell schlechter. Die Websuche kostet pro Suche zusätzlich und ist pro Foto auf drei Suchen begrenzt. Lehnt das Modell eine Anfrage ab, springt automatisch ein Ersatzmodell ein (Server-Fallback der Claude-API).

Der Schlüssel bleibt auf dem NAS. Er gehört nie in dieses Repository.

## Entwicklung

```bash
pip install -r requirements.txt pytest httpx
DATA_DIR=./data uvicorn app.main:app --reload --port 8080
pytest -q
```

Ohne `APP_PASSWORD` läuft die App ohne Login (nur für lokale Tests gedacht).

Technik: Python, FastAPI, SQLite, serverseitig gerenderte Seiten mit Jinja, etwas JavaScript für Formular und Etikett-Erkennung.

Die Schriften Playfair Display und Inter liegen unter `app/static/fonts` (SIL Open Font License).
