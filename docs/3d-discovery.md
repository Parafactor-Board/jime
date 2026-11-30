# 3D térkép – projektfelmérés (discovery)

Állapot: 2026-11-23. A felmérés a működő kódot nem módosította.

## 1. Projektstruktúra, belépési pontok, függőségek

| Rész | Hely | Szerep |
|---|---|---|
| Játékbővítmény | `JimeBridge/JimeBridge.cs` (BepInEx 5 + HarmonyX, Unity 2022.3) | A játék eseményeit JSONL-be írja: `<játék>/BepInEx/jime_events/events_<dátum>.jsonl` |
| Mesélő + GUI | `narrator/gui.py` (tkinter), indítás: `start.ps1` / `Inditas.cmd` | Követi az eseményfájlt, felolvas; a „Térkép ablak (teszt)” kapcsolóval nyitja a 2D térképet |
| **2D térkép** | `narrator/map_view.py` | `MapState` (lapállapot) + `TileArt` (lapkép-transzformáció) + `MapWindow` (tkinter Canvas) |
| Lapkép-illesztés | `narrator/tile_fit.py` | Tartalék: ha nincs UV-adat, a lapkép alfáját a hatszögekre illeszti (`data/tiles/fit.json`) |
| Eseménykövetés | `narrator/jime_narrator.py` → `Follower` | A legújabb `events_*.jsonl` követése (vagy elejéről) |
| Gyűjtő (külön) | `collector/jime_collector.py` | SQLite (`data/jime.db`) + HTTP API; a `tiles` táblában **nincs** `hexes`/`art`, ezért 3D-hez nem elég |
| Lapképek | `data/tiles/Tile<kód>.png` | 120 db, 1024×1024 RGBA, a játék `resources.assets`-éből (`tools/find_tile_art.py --export`) |
| Maszk/magasság | `data/tiles/masks/<kód>.png`, `data/tiles/height/<kód>.png` | Kézzel festhető: `tools/mask_editor.py` (R = víz, G = lomb; magasság: 128 = sík) |

Python-függőségek (`.venv`, Python 3.12): numpy, Pillow, requests, UnityPy, onnxruntime. Tesztek: `python -m unittest` (pytest nincs).

## 2. Honnan jönnek a lapadatok

**Forrás:** `JimeBridge.TilePostfix`, amely a `FFG.JIME.Tile.SetVisibility / SetSepiaTone / SetExploreState` metódusok után fut. Csak változáskor ír, és `"type":"tile"` eseményt ad:

| Mező | Jelentés | Pontosság |
|---|---|---|
| `code` | A lap GameObject-neve = lapazonosító **és oldal** (pl. `400A`, `209B`) | – |
| `id` | Unity `GetInstanceID()` – csak egy játékmeneten belül stabil | – |
| `pos` | `transform.position` x, y (**Unity világegység**, z elhagyva) | 4 tizedesre kerekítve (`Num`) |
| `rot` | `transform.eulerAngles.z` fokban, **lebegőpontos** | 4 tizedes |
| `local_rotations` | A játék belső forgatásszámlálója | egész |
| `section`, `visible`, `explored` | Szakasz, felfedve-e, felderítve-e (sépia ↔ színes) | – |
| `hexes` (első alkalommal) | A lap hatszög-középpontjai **lap-lokális** koordinátában (`InverseTransformPoint`) | 4 tizedes |
| `spaces` (első alkalommal) | Mezők (`<kód>_Space_n`) világkoordinátában | 4 tizedes |
| `art` (1.1+, ha megtalálja) | `texture`, `uv_points` = `[x, y, u, v]` lap-lokális mesh-csúcsok UV-vel, `local_bounds` | 4 tizedes |

A **Python oldali átvevő**: `narrator/map_view.py` → `MapState.on_event(ev)`. Ez tárolja a `tiles[id]` dict-ben a `code, pos, rot, visible, explored, hexes, spaces, art` mezőket. A hatszögek világhelyét a `MapState.hex_centres(tile)` adja: `pos + R(rot) · hex_local`.

**Valós minta** (`events_20261122_170743.jsonl`, 10 lap): a 400A adatai `pos = [14.6351, 15.9981]`, `rot = 120`, 16 hatszög, `art.texture = Tile400A`, UV-pontokkal. A forgatások ebben a játékban 60°, 120°, 180°, 240° és 300°. Ez **nem feltételezés**, a mező lebegőpontos, a kódnak tetszőleges szöget kezelnie kell.

## 3. 2D koordinátarendszer és transzformációk

- **Világ:** Unity-egység, x jobbra, y **fel**. Az origót a játék adja, nem a térkép közepe.
- **Hatszög:** a lap-lokális keretben csúcsos tetejű. A sarokugár `HEX_R = 1.0189`, a szomszédos középpontok távolsága `1.7648` (= √3 · 1.0189).
- **Lap-lokális → világ:** `world = pos + R(rot) · local`, ahol `R` a szokásos, óramutatóval ellentétes forgatás (`map_view._rotate`).
- **Lapkép → lokális:** `local = A · (u, v) + t`, ahol `u = X/w`, `v = 1 − Y/h`. Ezt a bővítmény `uv_points`-ából legkisebb négyzetekkel számolja a `map_view.uv_affine`. Tartalékként a `tile_fit.uv_affine_from_fit` alakillesztés adja. A képskála kb. 102 px/egység.
- **Világ → képernyő (2D):** `screen = (w/2 + (x − cx)·s, h/2 − (y − cy)·s)`, ahol a kamera `(cx, cy, s)`.
- **Teljes képernyőn** a 2D nézet 90°-kal elforgathatja a térképet (`_choose_view_rot`).

## 4. Hogyan viselkedik a 2D térkép új lap megjelenésekor

- A **teljes kompozíciót újrarajzolja** (`MapWindow.draw` minden állapotváltozáskor `canvas.delete("all")`).
- A kamera **automatikusan újrailleszt és középre igazít** a látható lapok befoglalójára (`_target_camera`, `CAMERA_EASE` könnyítés). Teljes képernyőn 90°-ot is fordulhat.
- **Következmény:** a 2D nézetben új lapnál a meglévő lapok **elmozdulnak a képernyőn**. Fizikai figurákkal ez nem használható. A 3D nézetben ezért rögzített, kalibrált kamera kell (lásd az architektúra-dokumentumot). A 2D nézethez nem nyúlunk, tartalékként változatlanul megmarad.

## 5. Megjelenítés a monitoron

A 2D nézet egy tkinter `Toplevel` ablak (`MapWindow`): F11 vagy dupla kattintás teljes képernyő, Esc kilépés. A GUI-ból a „Térkép ablak (teszt)” kapcsolóval nyílik, önállóan így: `python narrator/map_view.py [--file X.jsonl]`. Nincs böngésző vagy streaming.

## 6. Integrációs pont (döntés)

- A **3D adapter** a meglévő `MapState`-et használja, **importálva, nem módosítva**: `narrator/map_export.py`.
  - Ugyanazokat az eseményeket dolgozza fel, mint a 2D nézet.
  - A `pos`, `rot`, `hexes` és `uv_points` értékeket kerekítés nélkül írja ki egy JSON elrendezésfájlba: `data/3d/layout.json`, atomikus írással.
  - A lapkép UV-leképezését is kiírja (`A`, `t`) a forrás megjelölésével (`bridge` vagy `fit`).
- **Szállítás:** első körben fájl. A Godot félmásodpercenként figyeli a módosítási időt. Hálózati port nem kell. Ha később kell a valós idejű frissítés, a következő lépés egy 127.0.0.1-es WebSocket.
- A **Godot 4** nézet (`jime3d/`) külön program; a Python oldalt nem cseréli le.

## 7. Futtatókörnyezet

| Elem | Állapot |
|---|---|
| Godot 4 | Nem volt telepítve. **Letöltve:** 4.7.2-stable (hordozható), `.godot-bin/` |
| Blender | Nincs telepítve; a pilothoz nem kell (programozott geometria) |
| Git | A projekt **nem Git-repó**, ezért feature branch sincs; a 3D rész új mappákba kerül |
| Lapképek | Mind a 120 megvan (`data/tiles`) |
| Valós elrendezés | `events_20261122_170743.jsonl`: 10 lap UV-adattal |

## 8. Nyitott kérdések

1. **Fizikai elrendezés:** a monitor felbontása, mérete és tájolása még nem ismert. Ettől függ a kalibráció (egység/pixel, nézetforgatás).
2. **Bábuhelyek (eldöntve):** a figurák a mezőkre kerülnek. Egy mező a lapképen fehér vonallal határolt, több hatszögből álló terület; a 400A lapon 4 van. A hatszögek csak az illesztéshez kellenek. A játék mezőnként egy `Space` horgonyt küld, de ez megbízhatatlan: a 209B lap mindkét pontja a lap origójában van. Ezért a figurahely lapkánként kézzel adható meg (`tile.json` → `figure_spots_px`), és csak ennek hiányában használjuk a játék pontjait.
3. **Lapméret egy játékon belül:** a térkép mérete a kaland végéig nem ismert. A kamera nem igazodhat utána, ezért a kalibráció a teljes asztali területre szól. Túlcsorduláskor figyelmeztet.
4. **`id` élettartama:** csak egy játékmeneten belül stabil. Új játéknál (`map_reset` / `game_reset`) az elrendezés kiürül.
5. **Jogi keret:** a lapképek a játék saját assetjei, csak helyben használjuk őket. Korábban egy próbánál a `Tile400A.png` egy külső AI-videószolgáltatásba került (animációs teszt, 2026-11-22). A Depth Anything modell helyben futott. 2026-11-23-án a felhasználó kifejezett engedélyével (csak a 400A lapra) a `Tile400A.png` a Cursor képgenerátorába került. Az újrafestett, az eredetire illesztett textúra a `data/tiles/ai/Tile400A.png` fájlba került, és csak a 3D nézet használja. A dombormű stílus mélységbecslése (`tools/height.py --relief`, 400A és 209B) teljesen helyben fut, lapkép nem kerül külső szolgáltatásba. A Poly Haven CC0 assetek csak letöltések voltak, a felhasználó engedélyével.
