"""Egylapkás animációs próba: shaderes (WebGL) és AI-videós változat egymás mellett.

Kimenet: downloads/anim_test/index.html (önálló, a képek data URI-ként benne vannak),
valamint mask_preview.png a víz- (kék) és lombmaszk (zöld) ellenőrzéséhez.

    python tools/make_anim_test.py [--tile 400A]
"""
from __future__ import annotations

import argparse
import base64
import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
TILES = ROOT / "data" / "tiles"
OUT = ROOT / "downloads" / "anim_test"
MASKS = TILES / "masks"
HEIGHTS = TILES / "height"
SHADER = Path(__file__).with_name("anim_shader.frag")


def masks(img: Image.Image) -> tuple[np.ndarray, np.ndarray]:
    hsv = np.asarray(img.convert("RGB").convert("HSV"), dtype=np.float32) / 255.0
    h, s, v = hsv[..., 0] * 360, hsv[..., 1], hsv[..., 2]
    rgb = np.asarray(img.convert("RGB"), dtype=np.float32)
    alpha = np.asarray(img.getchannel("A"), dtype=np.float32) / 255.0
    water = (h > 175) & (h < 250) & (s > 0.25) & (v > 0.25)
    # A lomb sötét olajszín; a fű világosabb és zöldebb (G/R nagyobb).
    greener = rgb[..., 1] > 0.93 * rgb[..., 0]
    foliage = (h > 25) & (h < 150) & (s > 0.4) & (v > 0.08) & (v < 0.47) & (~greener | (v < 0.4))
    out = []
    for m in (water, foliage):
        m = Image.fromarray((m & (alpha > 0.5)).astype(np.uint8) * 255)
        m = m.filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.GaussianBlur(2))
        out.append(np.asarray(m))
    return out[0], out[1]


def tile_masks(code: str, img: Image.Image) -> tuple[np.ndarray, np.ndarray, bool]:
    """Kézzel festett maszk (R = víz, G = lomb), ha van; különben az automatikus tipp."""
    path = MASKS / f"{code}.png"
    if not path.exists():
        return (*masks(img), False)
    m = Image.open(path).convert("RGB").resize(img.size)
    soft = [np.asarray(m.getchannel(i).filter(ImageFilter.GaussianBlur(2))) for i in range(2)]
    return soft[0], soft[1], True


def tile_height(code: str, img: Image.Image) -> Image.Image:
    """Kézzel festett magasságtérkép (128 = sík), elsimítva; ha nincs, sík."""
    path = HEIGHTS / f"{code}.png"
    if not path.exists():
        return Image.new("L", img.size, 128)
    return Image.open(path).convert("L").resize(img.size).filter(ImageFilter.GaussianBlur(3))


def data_uri(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


PAGE = r"""<!doctype html>
<html lang="hu"><head><meta charset="utf-8"><title>Animált lapka próba – __TILE__</title>
<style>
 body{margin:0;background:#16150f;color:#e8dcc0;font:15px Segoe UI,sans-serif}
 header{padding:10px 16px;display:flex;gap:24px;align-items:center;flex-wrap:wrap}
 main{display:flex;gap:16px;padding:0 16px 16px;justify-content:center}
 figure{margin:0;text-align:center}
 figcaption{padding:6px;font-weight:600}
 canvas,video{width:min(46vw,88vh);height:min(46vw,88vh);background:#16150f;display:block}
 video{-webkit-mask-image:url(__TEX__);mask-image:url(__TEX__);mask-size:100% 100%}
 label{display:flex;gap:6px;align-items:center}
</style></head><body>
<header>
 <b>Lapka __TILE__</b>
 <label>Víz <input id="water" type="range" min="0" max="2" step="0.05" value="1"></label>
 <label>Szél <input id="wind" type="range" min="0" max="2" step="0.05" value="1"></label>
 <label>Felhőárnyék <input id="cloud" type="range" min="0" max="2" step="0.05" value="1"></label>
 <label>Domborzat <input id="relief" type="range" min="0" max="2" step="0.05" value="1"></label>
 <label>Nap iránya <input id="sun" type="range" min="0" max="360" step="5" value="225"></label>
 <label><input id="showmask" type="checkbox"> Maszk mutatása</label>
 <label><input id="still" type="checkbox"> Állókép (összehasonlításhoz)</label>
</header>
<main>
 <figure><canvas id="gl" width="1024" height="1024"></canvas><figcaption>A) Shader (valós idejű, eredeti felbontás)</figcaption></figure>
 <figure><video id="vid" src="__VIDEO__" autoplay loop muted playsinline></video><figcaption>B) AI-videó (480×480, ismétlődő)</figcaption></figure>
</main>
<script>
const FRAG = `__FRAG__`;
const VERT = `attribute vec2 p; varying vec2 v_uv;
void main(){ v_uv = vec2(p.x*0.5+0.5, 0.5-p.y*0.5); gl_Position = vec4(p,0,1); }`;

const cv = document.getElementById('gl');
const gl = cv.getContext('webgl', {antialias:false});
function sh(type, src){ const s=gl.createShader(type); gl.shaderSource(s,src); gl.compileShader(s);
  if(!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw gl.getShaderInfoLog(s); return s; }
const prog = gl.createProgram();
gl.attachShader(prog, sh(gl.VERTEX_SHADER, VERT)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, FRAG));
gl.linkProgram(prog); gl.useProgram(prog);
gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1,-1,1,-1,-1,1,1,1]), gl.STATIC_DRAW);
const loc = gl.getAttribLocation(prog,'p'); gl.enableVertexAttribArray(loc);
gl.vertexAttribPointer(loc,2,gl.FLOAT,false,0,0);
const U = n => gl.getUniformLocation(prog, n);
function texture(unit, src, name){ return new Promise(ok => { const im=new Image(); im.onload=()=>{
  gl.activeTexture(gl.TEXTURE0+unit); gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,im);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
  gl.uniform1i(U(name), unit); ok(); }; im.src=src; }); }
const $ = id => document.getElementById(id);
Promise.all([texture(0, "__TEX__", 'u_tex'), texture(1, "__MASK__", 'u_mask'),
             texture(2, "__HEIGHT__", 'u_height')]).then(() => {
  const t0 = performance.now(); let frozen = 0;
  (function frame(){
    const t = $('still').checked ? frozen : (frozen = (performance.now()-t0)/1000);
    gl.uniform1f(U('u_t'), t);
    gl.uniform1f(U('u_water'), +$('water').value);
    gl.uniform1f(U('u_wind'), +$('wind').value);
    gl.uniform1f(U('u_cloud'), +$('cloud').value);
    gl.uniform1f(U('u_showmask'), $('showmask').checked ? 1 : 0);
    gl.uniform1f(U('u_relief'), +$('relief').value);
    gl.uniform1f(U('u_sun'), +$('sun').value * Math.PI / 180);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    requestAnimationFrame(frame);
  })();
});
$('still').onchange = e => { const v=$('vid'); e.target.checked ? v.pause() : v.play(); };
</script></body></html>
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tile", default="400A")
    args = ap.parse_args()
    img = Image.open(TILES / f"Tile{args.tile}.png").convert("RGBA")
    water, foliage, manual = tile_masks(args.tile, img)
    mask = np.zeros((img.height, img.width, 4), np.uint8)
    mask[..., 0], mask[..., 1], mask[..., 3] = water, foliage, 255
    mask_img = Image.fromarray(mask, "RGBA")

    OUT.mkdir(parents=True, exist_ok=True)
    preview = np.asarray(img.convert("RGB"), dtype=np.float32) * 0.35
    preview[..., 2] += water * 0.65
    preview[..., 1] += foliage * 0.65
    Image.fromarray(np.clip(preview, 0, 255).astype(np.uint8)).save(OUT / "mask_preview.png")

    page = (PAGE.replace("__FRAG__", SHADER.read_text(encoding="utf-8"))
            .replace("__TILE__", args.tile)
            .replace("__TEX__", data_uri(img))
            .replace("__MASK__", data_uri(mask_img))
            .replace("__HEIGHT__", data_uri(tile_height(args.tile, img)))
            .replace("__VIDEO__", f"tile{args.tile}_loop.mp4"))
    (OUT / "index.html").write_text(page, encoding="utf-8")
    source = "kézi" if manual else "automatikus"
    print(f"{source} maszk: víz {water.mean() / 2.55:.1f}%  lomb {foliage.mean() / 2.55:.1f}%"
          f"  -> {OUT / 'index.html'}")


if __name__ == "__main__":
    main()
