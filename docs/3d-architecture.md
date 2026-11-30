# 3D térkép – architektúra

## Komponensek

```
JiME (Unity) ──JimeBridge──▶ events_*.jsonl ──▶ narrator/map_view.py:MapState   (2D térkép, változatlan)
                                              └─▶ narrator/map_export.py         (3D adapter, MapState-et importálja)
                                                        │  data/3d/layout.json (atomikus írás)
                                                        ▼
                                                  jime3d/ (Godot 4.7)
                                                    scripts/main.gd        kamera, kalibráció, fájlfigyelés, billentyűk
                                                    scripts/layout.gd      séma-ellenőrzés, változás-aláírás
                                                    scripts/tile_builder.gd lapcsomópont építése
                                                    scripts/overlay.gd     hibák, túlcsordulás, kalibrációs rajz
                                                    shaders/               terep, víz, fa
```

| Adat | Hely | Ki írja |
|---|---|---|
| Lapkép | `data/tiles/Tile<kód>.png` | `tools/find_tile_art.py --export` |
| Víz/lomb maszk (R/G) | `data/tiles/masks/<kód>.png` (kézi) → `data/tiles/masks_auto/<kód>.png` (tipp) | `tools/mask_editor.py`, `tools/prepare_tile_assets.py` |
| Magasság (128 = sík) | `data/tiles/height/<kód>.png` | `tools/mask_editor.py` (Magasság réteg) vagy vázlatból: `prepare_tile_assets.py` + `data/tiles/height_sketch/<kód>.json` |
| 3D asset-leíró | `jime3d/tiles/<kód>/tile.json` (+ opcionális `extra.tscn`) | kézzel |
| Kalibráció | `jime3d/calibration.json` | Godot, kalibrációs módban (Enter) |

## Elrendezés-séma (`layout.json`, `version: 1`)

```json
{"version": 1, "units": "jime_world", "hex": {"corner_radius": 1.0189, "neighbour_distance": 1.7648},
 "tiles": [{"id": 152668, "code": "400A", "texture": "Tile400A", "x": 14.6351, "y": 15.9981,
            "rotation_deg": 120, "visible": true, "explored": true, "order": 5,
            "hexes": [[0, 0], [-1.7648, -3.0568], ...],
            "spaces": [[0, 0], [-5.2944, 0], ...],
            "uv": {"source": "bridge", "a": [[a00, a01], [a10, a11]], "t": [tx, ty]}}]}
```

- Az `x`, `y`, `rotation_deg` és `hexes` mezők a bővítmény számai, másolva, kerekítés nélkül.
- Az `uv` a lapkép UV-ja és a lap-lokális koordináta közti affin leképezés: `local = a · (u, v) + t`.
  - A forrása a bővítmény `uv_points`-a (`bridge`).
  - Ha az hiányzik, a régi alakillesztés (`fit`).
  - Ha egyik sincs, `null`. Ekkor a lap egyszerű hatszögekként jelenik meg, tehát nem tűnik el.
- **Sorrend:** a felfedés sorrendje. A még nem látott lapok a végén vannak, azonosító szerint. Determinisztikus.
- Érvénytelen lap (hiányzó kód, nem véges szám, elfajult UV): a Python nem írja ki, a Godot kihagyja, és piros hibaüzenetet mutat.

## Koordináták

- **Világ (2D):** Unity-egység, x jobbra, y fel; `world = (x, y) + R(rotation_deg) · hex_local`.
- **Godot 3D:** `(x, y) → (x, 0, −y)`, a talajsík az `y = 0`. Egy lap csomópontja a `(x, 0, −y)` pontban van, `rotation.y = rotation_deg`. A lap-lokális pont `(lx, h, −ly)`.
  - Ellenőrzés: a lokális (1, 0) pont 90°-nál a világ (0, 1) pontjába kerül, Godotban (0, 0, −1). Ez megegyezik a 2D `_rotate` függvénnyel.
- **Lapkép:** Godot UV `(u, 1 − v)`, ahol `(u, v) = a⁻¹ · (local − t)`.

## Kamera és a figurák védelme

- **Ortografikus kamera.**
  - A `tilt_deg` szöggel délről dől meg (alapérték 18°), a `view_rotation_deg` 90°-os lépésben forgatja.
  - A `KEEP_HEIGHT` módban az `ortho_size` a függőleges látómező világegységben.
- **A kamerát kizárólag a `calibration.json` határozza meg.**
  - Játéknézetben nincs orbit, pan, zoom, követés vagy automatikus illesztés. Új lapnál a kamera nem mozdul, a meglévő lapok nem épülnek újra.
  - Mérve: a 400A egyetlen pixele sem változott, amikor a 209B megjelent; a közös él szegélysimítását leszámítva 0 pixel.
- **Túlcsordulás:** ha egy látható lap mezőközéppontja kívül esik a képen, piros felirat jelzi. A kamera akkor sem mozdul.
- **Kalibrációs mód (F2):**
  - talajrács világegységben;
  - figurahelyek: piros kereszt = a talajsík vetülete (2D referencia), zöld kör = a 3D felszín ugyanott; halvány pont = hatszögközép;
  - a célmonitor szerinti lépték centiméterben (`settings.json` → `monitor`);
  - a lapok külső élei színesen (rés és átfedés látható);
  - felbontás, vetület, lépték (px/egység), a legnagyobb mezőközép-eltérés pixelben.
  - Az illesztés (F) és a mentés (Enter) csak itt, kifejezett kérésre történik. A mentés a talaj → képernyő affin leképezést is kiírja (`ground_to_screen`).
- **Felbontásváltás:** ha a felbontás eltér a kalibráció felbontásától, figyelmeztetés jelenik meg, mert a pixelhelyek ilyenkor nem garantáltak.

## Terep, víz, fa (3D asset)

- **Háló:** hatszögenként 6 háromszög, mindegyik `grid_steps²` részre osztva. A közös csúcsoknak közös indexük van, így a normálok simák.
- **Magasság:**
  - `(height − 0,5) · 2 · relief_amplitude − river_depth · vízmaszk`;
  - ezt két tényező szorozza:
    - **talp (alapból kikapcsolva, `pad_radius` = `pad_blend` = 0):** a legközelebbi figurahelytől `pad_radius` sugárig 0, utána `pad_blend` alatt fokozatosan nő;
      a figurahely forrása: `tile.json` `figure_spots_px` (lapkép-pixel, kézi) > layout `spaces` (a játék Space pontjai, lap-lokálisan) > hatszögközepek (figyelmeztetéssel);
    - **lapszél:** a külső élektől `edge_blend` távolságon belül 0.
  - Ezért minden figurahely vízszintes és 0 magasan van, és a szomszédos lapok széle is 0. Mérve: 0,00 px figurahely-eltérés, rés nincs. A mező többi része szabadon domborodhat.
- **Víz:** külön sík háló (`water_level`) a vízmaszk felett.
  - A shader csak a színt, a fényt és a normált mozgatja.
  - Az alfa a torzítatlan maszkból jön, ezért a partvonal időben állandó.
- **Fák:** MultiMesh, determinisztikus elhelyezéssel (véletlenmag = lapkód).
  - Csak a lombmaszkon állnak, vízen nem, és a figurahelytől legalább `tree_keepout` távolságra.
  - A lomb színe a lapkép színe az adott ponton.
  - A ringás `y²`-tel nő, a talppont (y = 0) nem mozdul.
- **Animáció:** egyetlen globális `anim_time` paraméter. Szünetben (P) megáll, a geometria ettől független.
  - Mérve: két, időben távoli képkocka között csak a víz és a lombok pixelei változtak.
- **Stílus 3D módban (`tile.json` `style`):**
  - `texture`: a lapkép (vagy az `albedo` textúra) a 3D terepen.
  - `procedural`: a `ground_proc.gdshader` az anyagtérképből (`data/tiles/material/<kód>.png`) és a maszkból saját anyagokat rajzol. A víz saját színű, a fák fajtáját és színét a lapkép színe dönti el a fa helyén. SSAO és oldalfal is van. A lapkép csak paraméterforrás, nem jelenik meg.
  - A fák és sziklák Kenney GLB modellek, futás közben betöltve (`TileBuilder._model`: `GLTFDocument` → felületek anyagnév szerint összevonva, talppont y = 0, felületenként `wind_model.gdshader`). Modellenként egy MultiMesh. A fű egy MultiMesh a `grass.gdshader`-rel. Minden szél és hullám az `anim_time`-ot használja, ezért a P megállítja.
  - Mérve (90 képkocka): a mozgó pixelek 1,15%-a a víz, a parti hab, a lombok és a fű pixele. Az ösvények, a mezők és a lap széle nem változik.
  - `relief` (400A, 209B): a lapkép a `height_map` szerint kiemelt terepen, ráhelyezett modell nélkül. A magasságtérképet a `tools/height.py --relief` készíti helyi mélységbecsléssel: átfedő kivágások a teljes képre illesztve, a nagy léptékű lejtés levonva, az utak, a víz és a megadott téglalapok lapítva. A térkép G csatornája jelöli a lombot; ott a `ground.gdshader` 1–2 pixellel mozgatja a textúrát (`foliage_sway`), a geometria áll. A víz a lapkép színeit használja, hab nélkül. Mérve (90 képkocka): a pixelek 0,84%-a mozog, csak a vízen és a lombokon.
  - `hybrid`: félbehagyott kísérlet (lapkép + Poly Haven fa-impostorok, `impostor.gdshader`, `tools/bake_impostors.gd`). A kód megmaradt, egyik lap sem használja.
- **Napfény:** a nap iránya követi a nézet forgatását (`view_rotation_deg`), így a fény mindig a képernyő bal felső sarka felől jön, ahogy a festett lapokon. A `settings.json` `lighting` blokkja állítja: `sun_energy`, `sun_softness_deg`, `sun_color`, `ambient_energy`, `ambient_color`, `ssao_intensity`, `tonemap`, `exposure`, `hdri`. A fény semleges fehér, és az `exposure` 1,85, mert így a sík talaj a lapkép színében jelenik meg (403B: a középérték 1–2%-on belül egyezik, kiégés nincs). A háttér színét az expozíció nem változtatja.
- **Videó:** a Movie Maker az ablak méretében ment. Nagyobb felbontáshoz: `-- --render-frames=DIR --render-size=1920x1080` és mellé `--fixed-fps 30 --quit-after N`. Ilyenkor egy rejtett SubViewport ugyanazzal a kamerával PNG-kockákat ment, a 2D felirat nélkül.
- **Mód lapkódonként:**
  - `3d`: van `jime3d/tiles/<kód>/tile.json`;
  - `2d`: nincs leíró, sík lapkép, ugyanaz, mint a 2D nézet;
  - `hex`: nincs kép vagy UV.
  - Az F3 minden lapot ideiglenesen 2D-re vált. A tkinter 2D nézet független tartalék marad.

## Kapcsolat

Első kör: fájl, félmásodperces módosításiidő-figyeléssel. A lapcsomópont csak akkor épül újra, ha a lap aláírása (`code, texture, x, y, rotation_deg, hexes, uv`) változik. Az `explored` változása csak a sépia-paramétert állítja. Hálózati port nincs. Ha később valós idejű csatorna kell, egy 127.0.0.1-re kötött, tokennel védett WebSocket váltja a fájlfigyelést, ugyanezzel a sémával.
