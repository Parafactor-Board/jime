# JiME 3D térkép (prototípus)

Godot 4-es 3D nézet a meglévő Python 2D térkép mellé. A 2D térkép és a mesélő változatlan. Részletek: `docs/3d-discovery.md`, `docs/3d-architecture.md`. Lapka készítése és javítása lépésenként: `docs/lapka-keszites.md`.

A JiME a keretprogram egyik pluginja (`plugins/jime/`). Az alábbi parancsok ebből a mappából futnak; a közös `.venv` és `.godot-bin` a keretprogram gyökerében van (`..\..\`).

## Telepítés

- **Játék-bővítmény:** az indító „Bővítmény telepítése” gombja (`install_bridge.ps1`). Megkeresi a játékot a Steam-könyvtárakban (vagy `-GameDir "<mappa>"`), ha hiányzik, letölti és kicsomagolja a BepInEx 5.4.23.3 (x86) csomagot, majd bemásolja a `JimeBridge\JimeBridge.dll`-t a `BepInEx\plugins` mappába. A játék nem futhat közben. Ha nincs írási jog, rendszergazdaként indul újra. A DLL újrafordítása: `JimeBridge\build.ps1`.
- **Python:** a keretprogram közös `.venv`-je (numpy, Pillow). Új csomag nem kell.
- **Godot 4.7.2 (hordozható):** a keretprogram gyökerében, a `.godot-bin/` mappában van. Újratelepítéshez:
  ```powershell
  Invoke-WebRequest https://github.com/godotengine/godot/releases/download/4.7.2-stable/Godot_v4.7.2-stable_win64.exe.zip -OutFile ..\..\.godot-bin\godot.zip
  Expand-Archive ..\..\.godot-bin\godot.zip ..\..\.godot-bin
  ..\..\.godot-bin\Godot_v4.7.2-stable_win64_console.exe --headless --path jime3d --import
  ```
- **Blender:** nem kell; a pilot geometriája programból készül.

## Indítás

Az indító kártyáján három gomb van:
- **Útitárs:** `start.ps1 -NoGame`. Elindítja az adatgyűjtőt és a kezelőfelületet, a játékot nem.
  - Az adatgyűjtő (`collector/jime_collector.py`) csak akkor indul, ha a `http://127.0.0.1:8765/api/state` még nem válaszol. Rejtve fut, a naplója a `collector\collector.log` (hibák: `collector.err.log`).
  - Az Útitárs ablakának saját ikonja és tálcagombja van (`data/icon.ico`, a `tools/make_icon.py` rajzolja).
- **Játék indítása:** `start_game.ps1`. Steamen keresztül indítja a játékot, ha még nem fut.
- **Bővítmény telepítése:** `install_bridge.ps1` (lásd Telepítés). Elég egyszer, illetve a `JimeBridge.dll` frissítése után.

Az asztali, rögzített kamerás 3D nézetnek (`start3d.ps1`) nincs gombja, kézzel indítható:

```powershell
.\start3d.ps1                       # adapter követi a játékot + 3D térkép teljes képernyőn
.\start3d.ps1 -Windowed -Calibrate  # ablakban, kalibrációs módban
.\start3d.ps1 -Quality fast -ShowFPS  # fast, balanced (alapértelmezett) vagy high
.\start3d.ps1 -File "...\events_20261122_170743.jsonl"
```

Kézzel:

```powershell
..\..\.venv\Scripts\python.exe narrator\map_export.py                   # követés -> data\3d\layout.json
..\..\.godot-bin\Godot_v4.7.2-stable_win64.exe --path jime3d -- --fullscreen
```

A Godot-paraméterek a `--` után jönnek:

| Paraméter | Hatás |
|---|---|
| `--fullscreen` | teljes képernyő |
| `--calibrate` | kalibrációs módban indul |
| `--fit-calibration` | a kalibrációt a jelenlegi lapokra illeszti és elmenti |
| `--layout=PATH` | más elrendezésfájl |
| `--flat` | minden lap 2D |
| `--paused` | animáció nélkül indul |
| `--screenshot=PATH --frames=N` | képernyőkép, majd kilépés |

**Billentyűk:**
- `F11`: teljes képernyő;
- `P` vagy `Szóköz`: animáció szünet;
- `F2`: kalibráció;
- `F3`: 3D és 2D lapok váltása;
- `Ctrl+Q`: kilépés.

Kalibrációban:
- nyilak: mozgatás (Shift: finom);
- `+`/`-`: méret;
- `PgUp`/`PgDn`: döntés;
- `R`: 90°-os forgatás;
- `F`: illesztés a látható lapokra;
- `Enter`: mentés;
- `Esc`: elvetés.

## Az Útitárs ablaka

Az Útitárs vezérlőablaka (`narrator/gui.py`) CustomTkinterrel készül.
- **Megjelenés:** a Beállítások fül „Megjelenés” választója (sötét, világos vagy rendszer). Azonnal hat, és a `narrator/settings.json` `appearance` mezőjébe kerül.
- **Ami tkinter maradt:** a Kiejtés és a Kifejezések táblázata (`ttk.Treeview`, a CTk színeihez igazítva), valamint a térképablak rajzvászna (`map_view.py`).
- **DPI-kezelés:** a CTk saját DPI-kezelése ki van kapcsolva. A térképablak mentett helye, a monitorok és a beágyazott Godot-ablak így ugyanabban a koordinátarendszerben maradnak, mint eddig.

## Hangszerverek

A felolvasás hangszervere a Beállítások fül „Hangszerver” választójában cserélhető (`narrator/tts_backends.py`, a `settings.json` `tts_backend` mezője). A kiválasztott szerver mezői alatta jelennek meg; a „Mentés és újracsatlakozás” menti őket.

| Választás | Hol fut | Az Útitársban | Az indító Szolgáltatások… ablakában |
|---|---|---|---|
| XTTS (saját szerver) | `tts-server`, a saját gépeden | – | cím, jelszó |
| Piper | ezen a gépen | hangmodellek mappája (alapból `voices\`, `.onnx` + `.onnx.json`) | – |
| Windows hangjai | ezen a gépen (System.Speech, `narrator/windows_tts.ps1`) | – | – |
| OpenAI-kompatibilis szerver | saját gép (Kokoro, AllTalk, openedai-speech) | modell, hangok | cím, kulcs |
| OpenAI, ElevenLabs, Azure Speech, Google Cloud TTS | felhő | modell | API-kulcs, Azure-nál régió |

- **Címek és kulcsok:** a hangszerverek címét, kulcsát és az Azure-régiót a ParaFactor Board indítójának **Szolgáltatások…** ablakában kell megadni (`userdata/services.json`), és minden játék ugyanazt használja. Az Útitárs csak megmutatja a címet, és hogy van-e kulcs. A futó mesélő a következő felolvasásnál már az új értékeket használja, a „Mentés és újracsatlakozás” a kiírást is frissíti. A `narrator/settings.json` már nem tárol címet és kulcsot; a régi `url`, `key` és `tts.<név>` alatti kulcs az első mentéskor kikerül belőle. A `TTS_URL` és a `TTS_API_KEY` környezeti változót a mesélő már nem olvassa. Ehhez 26.12.24001-es vagy újabb indító kell.
- **Felhős szolgáltatások:** a felolvasott játékszövegek a szolgáltatóhoz kerülnek. Ezért csak akkor olvasnak fel, ha a hozzájárulás-jelölő be van kapcsolva (`tts.<név>.consent`), addig az állapotsor „hozzájárulás kell” üzenetet mutat. Az OpenAI-kompatibilis szervernél ez csak akkor kell, ha a cím nem helyi hálózati. Ott a hozzájárulás az akkor megadott címre szól (`tts.openai_compat.endpoint`): ha a cím az indítóban megváltozik, újra be kell jelölni.
- **A hangok szerverenként külön mentődnek** (`voice_profiles`), mert minden szervernek más hangnevei vannak. Visszaváltáskor a korábbi választás visszajön. Ha egy beállított hang nincs a szerveren, a beszéd-, majd a mesélőhangot, végül a szerver első hangját használja.
- **Egynyelvű hangok** (Piper, Windows, Azure, Google): ha a választott hang nem a felolvasás nyelvén beszél, a szerver első, azonos nyelvű hangja szól. Ha nincs ilyen, marad a választott.
- **Csak az XTTS használja** a hangtípusonkénti „temperature” értéket. A tempó mindenhol hat, a hanghatások (törp, ork, szellem…) is.
- **XTTS, gyorsabb megszólalás:** az Útitárs az első, hanghatás nélküli mondatot már szintézis közben lejátssza, a további mondatokat közben előkészíti. A hanghatásos mondatok és a régi szerverek megmaradnak a WAV-lejátszásnál. Az utolsó mondat után egy másodperc megszakítható csend marad. A folyamatos lejátszáshoz a friss szerverkonténert a szervergépen, a `tts-server` mappából a `docker compose up -d --build` paranccsal kell elindítani, majd az Útitársat újra kell indítani vagy újracsatlakoztatni. Az új szerver `/health` válaszában a `pcm_stream` értéke `true`.
- **Windows-hangok:** a System.Speech csak a régi (SAPI) hangokat látja. Ezen a gépen ez most csak a „Microsoft Zira Desktop” (angol). A Beállítások › Idő és nyelv › Beszéd alatt telepített újabb hangok (pl. magyar Szabolcs) ebben nem jelennek meg.

## Nyelvek

Az Útitárs felülete és a felolvasás hét nyelven működik: magyar, angol, német, francia, spanyol, olasz és lengyel. A beállítás helye: Beállítások fül, „Nyelv” keret.

- **Felület nyelve.** A `narrator/settings.json` `ui_language` mezőjében tárolódik, és újraindítás után érvényes.
  - Ha üres, az indító nyelvét veszi át (`KERET_LANG`), ha az sincs, magyar.
  - A térképablak és a Godot 3D nézet feliratai is ezt követik. A GUI a `jime3d/settings.json` `ui_language` mezőjébe is beírja.
- **Felolvasás nyelve.** A `narration_language` mező, értéke `auto` vagy nyelvkód.
  - Automatikus módban a mesélő a játék szövegéből ismeri fel a nyelvet a gyakori rövid szavak alapján (`narrator/language.py`). A felismert nyelv megmarad, amíg egy hosszabb szöveg egyértelműen másikat nem mutat. A rövid feliratok (gombok, menük) nem váltanak.
  - A választott nyelvet a mesélő a hangszervernek is elküldi (`"language"` a `/tts` kérésben).
- **Kiejtés- és kifejezéslista nyelvenként.** A Kiejtés és a Kifejezések fülön a „Nyelv” mezőben választható, melyik nyelv listáját szerkeszted. Felolvasáskor mindig a felolvasás nyelvének listája hat.
  - A programmal jövő sablon a `narrator\sablon\<nyelv>\` mappában van (`kiejtes.json`, `kifejezesek.json`, `kiejtes_jeloltek.txt`). Most csak magyar sablon van; a többi nyelv üresen indul.
  - A saját bejegyzések a `narrator\egyeni\<nyelv>\` mappába kerülnek. Ezek felülírják a sablont, és frissítéskor sem vesznek el.
  - A „Vissza a sablonra” gomb törli a saját bejegyzést. A kifejezéseknél a „Törlés” egy sablonsort csak kikapcsol.
  - Csak magyarul van automatikus kiejtési javaslat, számok szóval kiírása (`{n:jelzős}`, „1-gyel”) és ékezetcsere. Más nyelveken a `{n}` helyére a szám kerül, azt a hangszerver mondja ki.
  - A `narrator\kiejtes.json`, `kifejezesek.json` és `kiejtes_jeloltek.txt` a régi helyük; a tartalmuk átkerült a magyar sablonba, a program már nem olvassa őket.
- **Csak magyarul hat:** a „mondja az őr.” típusú puszta beszédjelölések elhagyása.
- **Ikonjelek más nyelveken.** A képesség- és jelzőikonokat (`GLYPH_*`) a `text_clean.GLYPH_WORDS` nyelvenkénti szavai helyettesítik. A „Test \uf463; 2” alakú próbákból „Test Might 2” lesz.
- **Fordítások.**
  - Helyük: `lang/<kód>.json`, `{"magyar szöveg": "fordítás"}` alakban. A Python-kódban `_("...")`, a Godot-szkriptekben `tr("...")` jelöli őket.
  - Ellenőrzés: `..\..\.venv\Scripts\python.exe tools\i18n_keys.py` (hiányzó vagy nem használt bejegyzések). Az `--update` felveszi az új kulcsokat.
- **Ami magyar marad:**
  - a napló belső üzenetei és a fejlesztői figyelmeztetések;
  - a térképablak elhelyezési szűrője (`PLACE_TILE_RE`): más nyelven a lapka-lerakási felszólítások térképablak mellett is elhangzanak.

## Kalibráció (asztali monitor)

1. A célmonitoron, teljes képernyőn: `.\start3d.ps1 -Calibrate`.
2. A teljes játékterülethez állítsd be (a kaland végéig minden lap férjen el), mert játék közben a kamera nem mozdul. Egy teljes felvett játékkal: `map_export.py --file X --until-seq N`, majd `F`.
3. `Enter`: a `jime3d/calibration.json` ettől kezdve minden induláskor ugyanazt a képet adja.
4. Ha a felbontás eltér a kalibrációétól, sárga figyelmeztetés jelenik meg.

**Asztal kerete:** ha a ParaFactor Board „Asztali kijelző…” varázslójában be van állítva, mekkora részt takar az asztal a monitor széleiből (`KERET_TABLE_SCREEN`), a teljes képernyő azon a monitoron csak a látható téglalapot fedi le. Ez a Godot-nézetre és a 2D térképre egyaránt érvényes, és az ablak felül marad, hogy ott se a tálca, se más ne lógjon bele. Ha nincs kiválasztva monitor a térképnek, a térkép az asztali kijelzőre kerül. A kalibrációt a keret beállítása után végezd el, mert a látható rész mérete eltér a teljes monitorétól.

## Csatatér (Battleboard kalandok)

A csatákat a játék saját 3D assetjeivel rajzolja: a táblákat a környezetükkel (erdő, szikla, város) és a tereptárgyakat (bokor, fal, tábortűz...).

1. Egyszeri export a telepített játékból: `python tools/export_battle_3d.py`. Eredmény: `data/3d/battle/*.glb`, a táblaskinek és az `index.json` (a forgatókönyvek tereptárgy-elforgatásaival együtt).
2. A `map_export.py` csatában a `layout.json` `battle` részébe írja a jelenetet, a táblákat (skin, láthatóság), a tereptárgyakat (fajta, hely, elforgatás) és a többi zsetont (ellenség, keresés stb.; ezek vékony korongként jelennek meg a játék zsetonképével).
3. A tábla kerete a skinjét követi, nem a jelenetet: Grass = erdő, Quarry = sziklák, Town = város. A Bandit Fortban például az erdei jelenet második, Quarry táblája körül sziklák vannak, mint a játékban.
4. Csatában a kamera a látható táblákra áll. A dőlése `settings.json` `battle_tilt_deg` (alapból 35°), a nagyítása `battle_zoom`, az elforgatása `battle_view_rotation_deg`. Mindhármat a GUI Térkép fülén lévő „Nézőpont” csúszkái állítják, a futó Godot-ablak menet közben átveszi őket. Csatában az egérgörgő nagyít, a jobb gombos húzás forgat, a középső gomb mindkettőt visszaállítja. A mentett kalibráció ettől változatlan marad.
5. A jelenet nevét és a tereptárgyak elforgatását a 1.3-as bővítmény küldi. Régebbi naplóknál a jelenetet a `RestAreaType` alapján becsli, az elforgatást a forgatókönyv-prefabból veszi.
6. A Fog és a Stream fajtának nincs 3D modellje, ezeket a játék 2D tokenképe jelöli a táblán.

A GUI Térkép fülén a „Térkép típusa” választja ki, mi jelenjen meg a térképablakban (mentett beállítás: `narrator/settings.json` → `map_style`):
- **Animált 3D térkép** (`"3d"`, ez az alapértelmezett): a térképablak megnyitásakor együtt indul a `map_export.py` és a Godot-ablak, és ez utóbbi a 2D rajz helyére kerül. A lapkák a domborműves változatok (`jime3d/tiles/<kód>/tile.json`, `"style": "relief"`, mind a 120 lapra), ringó lombbal, vízzel és fáklyákkal.
- **Sima 2D térkép** (`"2d"`): a korábbi, változatlan 2D rajz.
Menet közben is lehet váltani. A térképablak bezárása a 3D nézetet is leállítja. Ha a Godot nem indul el, a 2D rajz marad.

**Térkép → 3D grafika:** az „FPS mutatása” kapcsoló a 3D nézet jobb felső sarkában jelzi a képkockasebességet. A választott minőséget és a kapcsoló állapotát az Útitárs megjegyzi.

- **Gyors:** Mobile, 70%-os belső felbontás, élsimítás és dinamikus árnyékok nélkül.
- **Kiegyensúlyozott** (alapértelmezett): Mobile, 85%-os belső felbontás, 2× MSAA és egyszerű árnyékok.
- **Magas:** az eredeti Forward+ nézet teljes felbontásban, alapból 4× MSAA-val, lágy árnyékokkal és SSAO-val.

A Gyors és a Kiegyensúlyozott mód között a váltás élőben történik. A Magas módra vagy onnan visszaváltva az Útitárs automatikusan újraindítja a 3D nézetet a másik renderelővel. A kalibrációt, a feliratok felbontását és a sima 2D térképet a minőségváltás nem érinti.

A térképablakban a Godot `--follow` kapcsolóval fut. A hatszöges lapkatérkép ilyenkor mindig **felülnézet**, és a 2D térképhez hasonlóan a kaland összes lapjára illeszkedik (a már ismert, de még rejtett lapokra is, így felfedéskor nem ugrik). A forgatás a Térkép fül „Tájolás” beállítása (`settings.json` → `map_rotation`), a nagyítás a „Nagyítás” csúszka. A kalibráció és a túlcsordulás-jelzés ilyenkor nem számít. Döntött 3D nézet csak a csatatáblán van. Az asztali, rögzített kamerás használat (`start3d.ps1`) változatlan.

A 2D térkép (tkinter) csatában kétféle lehet. A Kinézet részben a „3D csatatér” kapcsoló választ közöttük, alapból a 2D az aktív.

A **Térkép → Kinézet → Jelzők az animált 3D térképen** pipa alapból be van kapcsolva. A játékban látható jelzőket a lapkák domborzata fölött mutatja, és menet közben ki- és bekapcsolható. A 2D térkép és a csatatér jelzőit nem érinti.

- **2D:** a játék 2D tereptokenjei. Az export a token tetőlapját rajzolja ki a token saját UV-leképezésével, a forgatókönyvben megadott mérettel. Helye: `data/map/terrain/`.
- **3D:** a 3D táblák a környezetükkel és a 3D tereptárgyak, felülnézetből. Elkészítésük az export után:
  `Godot_v4.7.2-stable_win64_console.exe --path jime3d --script res://tools/render_battle_sprites.gd`
  Eredmény: `data/map/battle3d/`.

## Új lap 3D assetként

1. Maszk: `tools/mask_editor.py` (Víz/Lomb), vagy kiindulásnak `python tools/prepare_tile_assets.py <kód>` (automatikus tipp a `masks_auto/` mappába).
2. Magasság: a szerkesztő Magasság rétege, vagy `data/tiles/height_sketch/<kód>.json` (csúcsok és völgyek pixelben), majd `prepare_tile_assets.py <kód>`. A kézzel festett térképet csak `--force` írja felül.
3. `jime3d/tiles/<kód>/tile.json` létrehozása (akár `{}`). Figurahelyet nem kell megadni. A nem kötelező `"figure_spots_px": [[x, y], ...]` (lapkép-pixelben) csak a kalibrációs jelzőket és a régi stílusok fa- és sziklaelhelyezését befolyásolja; ha hiányzik, a játék Space pontjai vagy a hatszögközepek számítanak. Itt felülírható bármelyik `settings.json` → `tile_defaults` kulcs (`relief_amplitude`, `trees`, `water`, `pad_radius` stb.). Kézi díszlet: `jime3d/tiles/<kód>/extra.tscn` (lap-lokális koordinátában). Külön 3D textúra: `"albedo": "tiles/ai/Tile<kód>.png"` (a `data/` mappához képest). Ugyanakkora legyen, mint az eredeti, és arra illesztve; a 2D térkép továbbra is az eredetit használja.
4. Procedurális stílus (`"style": "procedural"`): a lap a paramétereiből épül, a lapkép nem látszik. Előtte el kell készíteni az anyagtérképet: `python tools/make_material_map.py <kód> [--preview]`. Ez a `data/tiles/material/<kód>.png` fájlt írja: RGBA = fű, föld, szikla, út. A fehér mezőhatárok is utak.
   - Terep: zajjal rajzolt anyagok; a sziklák kiemelkednek (`rock_height`), a meder mélyül (`river_depth`).
   - Víz: saját mélységszín, parti hab, áramlás a meder mentén, hullámgyűrűk; a partvonal áll.
   - Fák: Kenney Nature Kit modellek (lombos, fenyő, őszi, `jime3d/thirdparty/kenney_nature/`) rétegzett széllel. Sűrűségük `tree_spacing`, a fenyők aránya `conifer_ratio`. A lombmaszk a kézi és az automatikus maszk összevonása (`foliage_auto`). `"models": false` esetén, vagy ha a modellek hiányoznak, a régi gömb- és kúpfák jelennek meg.
   - Sziklák az anyagtérkép szikla-részén: `rocks`, `rock_spacing`, `rock_size`, `rock_max`, `rock_keepout`.
   - Fű a fű/rét anyagon: `grass`, `grass_spacing`, `grass_height`, `grass_max`.
   - Oldalfal: `skirt_depth`.
   - Álló modellek (pl. híd): `"props": [{"model": "bridge_stone", "px": [x, y], "angle_deg": 0, "length_px": 60, "lift": 0}]`. Az `angle_deg` a modell X tengelyének iránya a képen, a `length_px` pedig a hossza pixelben.
5. Dombormű stílus (`"style": "relief"`, jelenleg a 400A és a 209B): a lapon csak az eredeti festmény látszik, a magasságát egy helyben futó mélységbecslő modell adja. Nincs ráhelyezett fa vagy szikla, a lap széle 0 magasan marad, ezért a lapok hézag nélkül illeszkednek.
   - Előkészítés: `prepare_tile_assets.py <kód>` (maszk), `make_material_map.py <kód>` (az utak és mezőhatárok lapításához), majd `python tools/height.py <kód> --relief [--preview]`. Az iránytű, a lapkód-címke és a felismert ikonok maguktól síkban maradnak (`tools/tile_marks.py`; ellenőrzés: `python tools/tile_marks.py <kód> --preview`). A 120 lapon az iránytűt mindig, a címkét 118 lapon találja meg (hibás: 103B, 223B). Ikonból egyelőre csak a 403B-n lévő fajtát ismeri; a barlanglapok háromszög- és hatszögjeleit nem. Ami kimarad, azt a `--flat X0,Y0,X1,Y1` (lapkép-pixelben, többször is megadható) pótolja; a `--no-auto-flat` kikapcsolja a felismerést. A `--reuse` a korábban kiszámolt mélységet használja, így a paraméterek gyorsan hangolhatók.
   - Kimenet: `data/tiles/relief/<kód>.png` (R = magasság, 128 = sík talaj; G = hol ringhat a lomb) és `<kód>_depth.npy` (gyorsítótár). A modell: `data/models/depth_anything_v2_small.onnx`, az `onnxruntime` futtatja, hálózat nem kell hozzá.
   - `tile.json`: `"style": "relief"`, `"height_map": "tiles/relief/<kód>.png"`, `relief_amplitude`, `river_depth`, `skirt_depth`, `water`, `foliage_sway` (0 = álló lomb), `water_foam`.
   - A `height_map` kulcs bármelyik stílusban felülírja az alapértelmezett magasságtérképet.
   - Fehér háromszögjelek (barlang, belső tér): forgatott mintával keresi, ezek is síkban maradnak.
   - Fáklyák: sötét környezetben a kis, világos, meleg fénypontok fénye lobog (a dombormű-térkép B csatornája, `ground.gdshader` `torch_flicker`). Szabadtéren nincs fáklya.
   - Laponkénti javítás a `tile.json`-ban (a `height.py --relief` olvassa, újragenerálás után is megmarad): `flat_px` (síkban marad), `still_px` (nem ring, nem lobog), `torch_px: [[x, y], ...]` (kimaradt fáklya), `"torches": false`; a 3D-nézetben `"water": false`, `"foliage_sway": 0`, `"torch_flicker": 0`.
   - Ringó lomb kézi jelölése: a videó egy képkockáján pirossal karikázd be a lombot, majd `python tools/sway_from_marks.py <kód> jelolt.png --preview` → `data/tiles/sway/<kód>.png` (a `height.py --relief` ezeken a helyeken mindig ringat). Nyitott, a sötét lomb határát követő vonalakhoz: `--dark` (a vonalakhoz érő, a vonalak menti fényességnél sötétebb foltok ringanak).
  - Sorozatgyártás videóval: `python tools/batch_relief.py <kódok>` vagy `--from 200A --count 10` → `downloads/videos/<kód>.mp4` és `.png`. A meglévő `tile.json`-t nem írja felül.
   - Játéknapló nélküli próba (pl. 403B): `python tools/layout_from_image.py <kód>` a lapkép alfa-maszkjából és az iránytűből `data/3d/layout_<kód>.json` elrendezést számol (ellenőrző kép: `downloads/fitcheck/<kód>.png`). Saját kamerához: `-- --layout=../data/3d/layout_<kód>.json --calibration=<másolat>.json --fit-calibration`; a `--calibration` miatt a `jime3d/calibration.json` nem íródik felül. Videó: `--render-frames=DIR --render-size=1920x1080` (lásd `docs/3d-architecture.md`, „Videó”).
6. Kísérleti, félbehagyott stílus: `"style": "hybrid"` (lapkép + fotóalapú fa-impostorok a `tree_spots_px` helyeken). A kód és az assetek megmaradtak, de egyik lap sem használja.
7. A megjelenítőt nem kell módosítani. Leíró nélkül a lap 2D lapként jelenik meg.

## Tesztelés

```powershell
cd narrator; ..\..\..\.venv\Scripts\python.exe -m unittest; cd ..   # 48 teszt, köztük 15 az adapterre (test_map_export.py)
..\..\.godot-bin\Godot_v4.7.2-stable_win64_console.exe --headless --path jime3d --import   # GDScript-fordítás
```

**Kétlapos bemutató** (a 400A és a 209B is dombormű; a 209B futás közben jelenik meg):

```powershell
$f = "C:\Program Files (x86)\Steam\steamapps\common\Journeys in Middle-earth\BepInEx\jime_events\events_20261122_170743.jsonl"
..\..\.venv\Scripts\python.exe narrator\map_export.py --file $f --until-seq 731 --only 400A --out data\3d\layout.json
..\..\.godot-bin\Godot_v4.7.2-stable_win64.exe --path jime3d    # külön ablakban
..\..\.venv\Scripts\python.exe narrator\map_export.py --file $f --until-seq 731 --only "400A,209B" --replay 4 --out data\3d\layout.json
```

**Ellenőrzött eredmények** (képernyőképek: `downloads/anim_test/`). Az első két sor még abból az állapotból való, amikor a 209B 2D lap volt; a dombormű stílussal nem mértem újra. Ott annyi ellenőrzött, hogy a két lap hibaüzenet nélkül épül fel és a közös élen nincs rés (`rel_2tiles.png`).

| Ellenőrzés | Eredmény |
|---|---|
| A 400A belseje, amikor a 209B megjelenik | 0 pixel eltérés (csak a közös él élsimított pixelei változtak) |
| Újraindítás ugyanazzal a kalibrációval | 0 pixel eltérés |
| Futó animáció két képkockája között | csak a víz és a lombok pixelei változnak |
| Mezőközép 2D és 3D vetülete között | 0,00 px |
| Közös él | nincs rés, nincs átfedés |

## Ismert korlátok

- **Domborzat:** a mezők közepe sincs lapítva (`pad_radius` = 0, `pad_blend` = 0), csak a lapok szélei maradnak 0 magasan a hézagmentes illesztéshez. A domborzat a 18°-os döntés miatt legfeljebb néhány pixellel tolja el a képet (400A: 2,5 px 1600 × 900-on). Ha mégis kellene sík talp, a két értéket 0 fölé kell állítani. A felülnézet és a 18°-os döntés miatt a hatás főleg árnyékolásból és a fákból jön. Erősíthető a `relief_amplitude` és a `tilt_deg` értékkel.
- **Fák:** a dombormű stílusban a festett fák maguk emelkednek ki, külön famodell nincs. A `texture` stílusban egyszerű helyőrző formák (törzs és gömb) ülnek a festett fák fölött.
- **400A magassága:** a dombormű stílus a gépi becslést használja (`data/tiles/relief/400A.png`); a régi kézi vázlat (`data/tiles/height/400A.png`) megmaradt.
- **Látvány:** köd és fényeffekt még nincs. Hiányzik a sépia → színes átmenet animációja is.
- **Célmonitor:** a felbontása és mérete még nem ismert, a kalibrációt rajta kell elvégezni.
- **Adapter:** fájlon át kommunikál, félmásodperces késéssel.

## Kézi munka, automatizálható, bizonytalan

**Kézi:**
- lapkánként a magasság megfestése (vagy vázlat);
- a maszk javítása;
- a `tile.json` létrehozása;
- egyedi díszletek (`extra.tscn`);
- a célmonitor kalibrációja.

**Automatizálható:**
- lapelhelyezés és forgatás, UV (a bővítményből);
- maszk-kiindulás (színtipp);
- fák elhelyezése, víz;
- 2D tartalék;
- túlcsordulás-jelzés;
- egyezés- és stabilitástesztek képernyőképpel.

**Bizonytalan:**
- **Magasságtérkép gépi becslése:** a Depth Anything egyetlen futással használhatatlan volt (a lapot ferdén fotózott kártyának látta). A `tools/height.py --relief` ezt átfedő kivágásokkal, a lejtés levonásával és a háttér kitöltésével javítja; a 400A és a 209B lapon működik, a többi lapon még nincs kipróbálva. Az eredmény dombormű (2,5D): a kiemelkedő fák és sziklák oldalán a festék megnyúlik, alávágás nincs.
- **Hardver:** a célgép GPU-ja (Forward+ renderer; gyenge gépen `rendering/renderer/rendering_method = "gl_compatibility"`).
- **Assetek:** a játékassetek felhasználásának jogi kerete.
