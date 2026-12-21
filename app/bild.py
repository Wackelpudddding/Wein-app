"""Flaschenbilder aus dem Netz holen und für die Karteikarte aufbereiten."""

from __future__ import annotations

import io
import ipaddress
import socket
import urllib.request
from urllib.parse import urlsplit

from PIL import Image, ImageChops, ImageOps

MAX_BYTES = 15 * 1024 * 1024
TIMEOUT = 15
RATIO = 3 / 4  # Seitenverhältnis der Fotos auf der Karteikarte


class BildError(Exception):
    pass


def check_url(url: str) -> None:
    """Nur https und nur öffentliche Adressen, damit kein Link ins Heimnetz zeigt."""
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port or 443
    except ValueError as exc:
        raise BildError("Der Bild-Link ist ungültig.") from exc
    if parts.scheme != "https" or not host:
        raise BildError("Der Bild-Link muss mit https:// beginnen.")
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise BildError("Die Bild-Seite ist nicht erreichbar.") from exc
    if not all(ipaddress.ip_address(info[4][0].split("%")[0]).is_global for info in infos):
        raise BildError("Der Bild-Link zeigt nicht auf eine öffentliche Seite.")


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url: str) -> bytes:
    check_url(url)
    request = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; Weinkeller)", "Accept": "image/*"})
    try:
        with urllib.request.build_opener(_CheckedRedirects).open(request, timeout=TIMEOUT) as response:
            data = response.read(MAX_BYTES + 1)
    except (OSError, ValueError) as exc:  # URLError und Zeitüberschreitung sind OSError
        raise BildError("Das Bild konnte nicht geladen werden.") from exc
    if len(data) > MAX_BYTES:
        raise BildError("Das Bild ist zu groß.")
    return data


def prepare(data: bytes) -> Image.Image:
    """Vor einfarbigem Hintergrund kommt die Flasche ganz und mittig ins Bild, sonst bleibt es, wie es ist."""
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGBA")
    except Exception as exc:  # noqa: BLE001 - ungültige Datei
        raise BildError("Unter dem Bild-Link liegt kein lesbares Bild.") from exc
    white = Image.new("RGBA", img.size, "white")
    img = Image.alpha_composite(white, img).convert("RGB")
    w, h = img.size
    corners = [img.getpixel(p) for p in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
    if any(max(channel) - min(channel) > 24 for channel in zip(*corners)):
        return img
    white = min(min(c) for c in corners) >= 240
    back = (255, 255, 255) if white else corners[0]
    diff = ImageChops.difference(img, Image.new("RGB", img.size, back)).convert("L")
    box = diff.point(lambda v: 255 if v > 16 else 0).getbbox()
    if not box:
        raise BildError("Das Bild ist leer.")
    img = img.crop(box)
    height = max(img.height, img.width / RATIO) * 1.08
    size = (round(height * RATIO), round(height))
    canvas = Image.new("RGB", size, back)
    canvas.paste(img, ((size[0] - img.width) // 2, (size[1] - img.height) // 2))
    return canvas


def fetch(url: str) -> Image.Image:
    return prepare(download(url))
