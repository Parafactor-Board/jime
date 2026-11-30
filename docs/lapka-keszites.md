# Dombormű-lapka készítése és javítása

## Még hibás lapkák (javításra várnak)

A felhasználó jelezte, hogy ezek a lapkák még hibásak (2026-11-30). A csoportok a bejelentés szerintiek; a hiba leírása még hiányzik.

| Csoport | Lapkák | Hiba |
|---|---|---|
| 1. | 104A | – |
| 2. | 404A, 223A, 224A, 226A, 317A, 318A, 319B, 401A | – |
| 3. | 312B, 307B, 225B | – |
| 4. | 202B, 208B, 215B | – |

Ha egy lapka elkészült, töröld innen. A javítás menetét a 4. fejezet írja le.

Ez az útmutató a 3D térkép animált domborműves lapkáiról szól (`"style": "relief"`). Mind a 120 lapka elkészült; ez a leírás az újrageneráláshoz és a javításokhoz kell. A háttér és a többi stílus leírása: `README-3D.md`, „Új lap 3D assetként”.

Minden parancs a JiME plugin mappájából (`c:\tmp\gyuruk\plugins\jime`) fut, a keretprogram közös `.venv` Pythonjával:

```powershell
cd c:\tmp\gyuruk\plugins\jime
$py = "..\..\.venv\Scripts\python.exe"
```

Minden helyben fut, a lapkép nem kerül külső szolgáltatásba. A mélységbecslő modell: `data/models/depth_anything_v2_small.onnx`.

## 1. Mi miből lesz

| Fájl | Mi ez | Ki írja |
|---|---|---|
| `data/tiles/Tile<kód>.png` | az eredeti lapkép (1024 × 1024, ebben mérünk minden pixelt) | a játékból exportálva |
| `data/tiles/masks_auto/<kód>.png` | automatikus maszk (R = víz, G = lomb) | `prepare_tile_assets.py` |
| `data/tiles/masks/<kód>.png` | kézzel javított maszk (ha van, ez az erősebb) | `mask_editor.py` |
| `data/tiles/material/<kód>.png` | anyagtérkép (utak, mezőhatárok lapításához) | `make_material_map.py` |
| `data/tiles/relief/<kód>.png` | **a dombormű**: R = magasság (128 = sík), G = ringó lomb, B = fáklyafény | `height.py --relief` |
| `data/tiles/relief/<kód>_depth.npy` | a mélységbecslés gyorsítótára (`--reuse` ezt használja) | `height.py --relief` |
| `data/tiles/sway/<kód>.png` | kézzel jelölt ringó lomb | `sway_from_marks.py` |
| `jime3d/tiles/<kód>/tile.json` | **a lapka beállításai és kézi javításai** | `batch_relief.py` (csak ha még nincs), utána kézzel |
| `downloads/videos/<kód>.mp4`, `.png` | ellenőrző videó és állókép | `batch_relief.py` |

A `tile.json`-t a sorozatgyártás soha nem írja felül, ezért minden kézi javítás ide kerüljön: újragenerálás után is megmarad.

## 2. Lapka elkészítése (egy paranccsal)

```powershell
& $py tools\batch_relief.py 305A                 # egy lapka
& $py tools\batch_relief.py 305A 305B 306A       # több lapka
& $py tools\batch_relief.py --from 200A --count 10
```

Lapkánként kb. 2–4 perc. Lépései:
1. `layout_from_image.py`: próbaelrendezés a lapképből (a videóhoz, a játék nélkül).
2. `prepare_tile_assets.py`: automatikus maszk.
3. `make_material_map.py`: anyagtérkép.
4. `height.py --relief --reuse`: a dombormű; az iránytű, a lapkód és a felismert jelek síkban maradnak.
5. `tile.json`, ha még nincs. A víz akkor kapcsol be, ha a maszk szerint a lap több mint 1%-a víz.
6. Videó: `downloads/videos/<kód>.mp4` (10 mp, 1920 × 1080) és egy állókép, `<kód>.png`.

Hiba esetén a sorozat megy tovább, a hiba a kimenetbe és a `downloads/videos/batch_log.jsonl` naplóba kerül. Ha a Godot néma hibával túl kevés képkockát ad, magától kétszer újrapróbálja.

A **209B, a 400A és a 403B** kézzel hangolt lapkák. Ezeknél inkább csak a 4. lépést futtasd (lásd lent), ne a teljes sorozatot.

## 3. Ellenőrzés

1. Nézd meg a videót: `downloads\videos\<kód>.mp4`.
2. Figyeld:
   - csak a lomb ring-e (épület, függöny, szikla ne mozogjon);
   - a víz tényleg víz-e (a fénysugár, kék fakéreg nem);
   - a fáklyák lobognak-e, és nincs-e hamis fáklya (ikon, virág, levél);
   - az iránytű, a lapkód és az ikonok laposak-e;
   - nincs-e furcsa púp vagy gödör.
3. Sok lapka gyors átnézése: összesítő kép az állóképekből (`downloads/videos/sheet_*.png`).
4. A felismert sík jelek külön is ellenőrizhetők:
   ```powershell
   & $py tools\tile_marks.py 305A --preview
   ```

## 4. Javítás

A pixelkoordináták mindig az eredeti `data/tiles/Tile<kód>.png` képen értendők (0–1023). Egy képszerkesztőben (pl. Paint) a kurzor alatt kiolvasható.

### Javítás menete

1. Írd be a javítást a `jime3d/tiles/<kód>/tile.json`-ba (lásd a táblázatot).
2. Futtasd újra a lapkát:
   ```powershell
   & $py tools\batch_relief.py <kód>
   ```
   A mélységet nem számolja újra (`--reuse`), ezért gyors.
3. Nézd meg újra a videót.
4. A futó 3D térkép a változást újraindítás után mutatja: a mesélő Térkép fülén válts „Sima 2D térkép”-re, majd vissza.

### Gyakori hibák

| Hiba | Javítás a `tile.json`-ban | Példa |
|---|---|---|
| Valami síkban kellene maradjon (címke, ikon, jel) | `"flat_px": [[x0, y0, x1, y1], ...]` | 103B, 223B lapkód |
| Valami mozog, pedig nem kellene (ház, torony, függöny) | `"still_px": [[x0, y0, x1, y1], ...]` | 103B torony |
| Az egész lapon semmi ne ringjon | `"foliage_sway": 0.0` | 104B (belső tér) |
| Hamis víz hullámzik | `"water": false` | 104B fénysugarak |
| A meder ne mélyüljön | `"river_depth": 0.0` | 104B |
| Hamis fáklya villog | `"torches": false` (az automatikus felismerés ki) | 104A lángikon |
| Kimaradt fáklya | `"torch_px": [[x, y], ...]` (a láng közepe) | 104B (a 3 fáklyából egy maradt ki) |
| Semmilyen fáklya ne lobogjon | `"torch_flicker": 0` | – |
| Túl erős vagy gyenge domborzat | `"relief_amplitude": 0.45` (kisebb: laposabb) | – |

A `"torches": false` és a `"torch_px"` együtt is használható: csak a megadott fáklyák lobognak.

Példa (a 104B lapka):

```json
{
 "style": "relief",
 "height_map": "tiles/relief/104B.png",
 "water": false,
 "foliage_sway": 0.0,
 "river_depth": 0.0,
 "torch_px": [[356, 568]],
 "relief_amplitude": 0.45,
 "grid_steps": 28,
 "skirt_depth": 0.25
}
```

### Lomb, ami nem ring (kézi jelölés képernyőképen)

Ha a fák vagy bokrok nem mozognak, ki lehet jelölni őket. Ehhez nem kell pixelt mérni.

1. Állítsd meg a videót, és készíts róla képernyőképet (a lejátszó sávja is rajta lehet).
2. Pirossal karikázd be a lombot (bármilyen rajzolóval, élénkpiros vonallal).
3. Futtasd:
   ```powershell
   & $py tools\sway_from_marks.py 103A jelolt.png --preview
   ```
   - **Zárt karikák** (egy-egy bokor köré): így, kapcsoló nélkül.
   - **Nagy erdő, nyitott vonalakkal** (a vonal a sötét lomb határát követi, a lap szélébe fut): tedd hozzá a `--dark` kapcsolót. Ekkor a vonalakhoz érő, a vonalaknál sötétebb részek ringanak (104A).
4. Ellenőrizd a `downloads\anim_test\sway_<kód>.png` képet: piros = ringani fog. Az „egyezés” értéke 0,8 fölött jó; ha kisebb, a képernyőkép nem illeszkedett a lapra.
5. `& $py tools\batch_relief.py <kód>`

A jelölés a `data/tiles/sway/<kód>.png` fájlba kerül, és minden újrageneráláskor érvényes. Ha a jelölés nem kell, töröld ezt a fájlt, majd futtasd újra a lapkát.

### Csak a dombormű újraszámolása (videó nélkül)

```powershell
& $py tools\height.py 305A --relief --reuse --preview
& $py tools\height.py 305A --relief --reuse --flat 600,220,720,310      # egyszeri síkban tartás
& $py tools\height.py 305A --relief                                    # a mélységet is újraszámolja (lassú)
```

A kimenetben a `sík:` sorok a síkban tartott téglalapokat, a `fáklya: N db` a fáklyák számát mutatja. A `--no-auto-flat` kikapcsolja az iránytű, a címke és a jelek automatikus felismerését.

### Víz- és lombmaszk kézi festése

Ha a víz rossz helyen van, és a `"water": false` túl durva:

```powershell
& $py tools\mask_editor.py            # böngészőben nyílik: http://127.0.0.1:8766
```

A Víz (R) és a Lomb (G) réteget lehet festeni. A mentett kézi maszk a `data/tiles/masks/<kód>.png` fájlba kerül, és erősebb az automatikusnál. Utána: `& $py tools\batch_relief.py <kód>`.

## 5. Visszajelzés az ügynöknek

A javítást rá lehet bízni a Cursor ügynökre is. Küldd el:
- a lapka kódját;
- a videó egy képkockáját, rajta pirossal bekarikázva a hibás részt;
- egy mondatot arról, mi a gond (pl. „ez ne mozogjon”, „ez fáklya”, „ez mind fakorona”).

## 6. Ismert korlátok

- A lomb ringása legalább 1,5 képernyőpixel (`jime3d/shaders/ground.gdshader`, `sway_min_px`), hogy a teljes térképnyi nézetben, kicsi lapokon is látsszon. Közelről a festményhez mért 1–2 képpont a nagyobb.

- A lapkód-címkét két lapon (103B, 223B) nem találja meg; ott `flat_px` kell.
- Ikonból csak a 403B-n lévő fajtát és a barlangok fehér háromszögeit ismeri; a többi ikont `flat_px`-szel kell síkban tartani.
- A fáklyafelismerés világos, meleg foltokat keres sötét környezetben, ezért ikont, virágot vagy levelet is fáklyának nézhet. Ilyenkor `"torches": false` és kell esetén `torch_px`.
- A domborzat 2,5D: a kiemelkedő részek oldalán a festék megnyúlik, alávágás nincs.
