"""Maszkszerkesztő: kézzel jelölhető, mi víz és mi lomb a lapkákon.

    python tools/mask_editor.py [--port 8766] [--no-browser]

A maszkok a data/tiles/masks/<kód>.png fájlokba kerülnek (R = víz, G = lomb),
a magasságtérképek a data/tiles/height/<kód>.png fájlokba (szürke, 128 = sík).
Ha egy lapkának még nincs mentett maszkja, a szerkesztő az automatikus tippet tölti be.
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from make_anim_test import HEIGHTS, MASKS, SHADER, TILES, masks  # noqa: E402

PAGE = Path(__file__).with_name("mask_editor.html")
CODE = r"([0-9A-Za-z]+)"


def tile_codes() -> list[str]:
    def key(code: str) -> tuple[int, str]:
        digits = re.match(r"\d+", code)
        return (int(digits.group()) if digits else 0, code)
    return sorted((p.stem[4:] for p in TILES.glob("Tile*.png")), key=key)


def auto_mask_png(code: str) -> bytes:
    img = Image.open(TILES / f"Tile{code}.png").convert("RGBA")
    water, foliage = masks(img)
    out = np.zeros((img.height, img.width, 4), np.uint8)
    out[..., 0], out[..., 1], out[..., 3] = water, foliage, 255
    buf = io.BytesIO()
    Image.fromarray(out, "RGBA").save(buf, "PNG")
    return buf.getvalue()


def flat_height_png(code: str) -> bytes:
    size = Image.open(TILES / f"Tile{code}.png").size
    buf = io.BytesIO()
    Image.new("L", size, 128).save(buf, "PNG")
    return buf.getvalue()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass

    def _send(self, body: bytes, ctype: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status: int, msg: str) -> None:
        self._send(msg.encode("utf-8"), "text/plain; charset=utf-8", status)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/":
            html = PAGE.read_text(encoding="utf-8").replace("__FRAG__", SHADER.read_text(encoding="utf-8"))
            return self._send(html.encode("utf-8"), "text/html; charset=utf-8")
        if url.path == "/api/tiles":
            saved = {p.stem for p in MASKS.glob("*.png")} | {p.stem for p in HEIGHTS.glob("*.png")}
            data = [{"code": c, "saved": c in saved} for c in tile_codes()]
            return self._send(json.dumps(data).encode(), "application/json")
        if m := re.fullmatch(rf"/tile/{CODE}\.png", url.path):
            path = TILES / f"Tile{m[1]}.png"
            if not path.exists():
                return self._error(404, "nincs ilyen lapka")
            return self._send(path.read_bytes(), "image/png")
        if m := re.fullmatch(rf"/mask/{CODE}\.png", url.path):
            if not (TILES / f"Tile{m[1]}.png").exists():
                return self._error(404, "nincs ilyen lapka")
            saved = MASKS / f"{m[1]}.png"
            if saved.exists() and "auto" not in parse_qs(url.query):
                return self._send(saved.read_bytes(), "image/png")
            return self._send(auto_mask_png(m[1]), "image/png")
        if m := re.fullmatch(rf"/height/{CODE}\.png", url.path):
            if not (TILES / f"Tile{m[1]}.png").exists():
                return self._error(404, "nincs ilyen lapka")
            saved = HEIGHTS / f"{m[1]}.png"
            if saved.exists():
                return self._send(saved.read_bytes(), "image/png")
            return self._send(flat_height_png(m[1]), "image/png")
        self._error(404, "nincs ilyen oldal")

    def do_POST(self):
        m = re.fullmatch(rf"/(mask|height)/{CODE}\.png", urlparse(self.path).path)
        if not m or not (TILES / f"Tile{m[2]}.png").exists():
            return self._error(404, "nincs ilyen lapka")
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        try:
            img = Image.open(io.BytesIO(body)).convert("RGB")
        except Exception as exc:  # noqa: BLE001
            return self._error(400, f"hibás kép: {exc}")
        if m[1] == "mask":
            MASKS.mkdir(parents=True, exist_ok=True)
            r, g, _ = img.split()
            Image.merge("RGB", (r, g, Image.new("L", img.size, 0))).save(MASKS / f"{m[2]}.png", optimize=True)
        else:
            HEIGHTS.mkdir(parents=True, exist_ok=True)
            img.getchannel("R").save(HEIGHTS / f"{m[2]}.png", optimize=True)
        print(f"mentve: {m[1]} {m[2]}", flush=True)
        self._send(b"ok", "text/plain")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    ThreadingHTTPServer.allow_reuse_address = False  # Windowson különben két példány is ráülne a portra
    try:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        sys.exit(f"A {args.port}-es port foglalt – valószínűleg már fut egy szerkesztő.")
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Maszkszerkesztő: {url}  (leállítás: Ctrl+C)", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
