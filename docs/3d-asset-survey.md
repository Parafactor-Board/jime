# Ingyenes, nyílt Godot 4 bővítmények és assetek – felmérés (2026-11-23)

**Szempontok:**
- Godot 4.7.2, a hivatalos (nem .NET) build, Forward+ renderelő.
- Rögzített, felülről néző ortografikus kamera; nincs játékos, nincs ütközés.
- A lapok futás közben, kódból épülnek. Szerkesztőben kézzel festő eszközök csak korlátozottan használhatók.
- Csak szabad licenc (MIT vagy CC0); nincs újraterjesztési tilalom.

A licenceket és a verziókat a forrásoldalakon ellenőriztem. Telepítés előtt minden csomagban újra meg kell nézni a `LICENSE` fájlt.

## Ajánlott

| Név | Mire | Licenc | Godot | Miért jó nekünk | Kockázat |
|---|---|---|---|---|---|
| **Kenney Nature Kit** ([kenney.nl](https://kenney.nl/assets/nature-kit), [OpenGameArt](https://opengameart.org/content/nature-kit)) | 330+ low-poly modell: lombos és fenyőfák, sziklák, sziklafalak, növények | CC0 | glTF/GLB, közvetlen import | A gömb- és kúpfák helyett valódi famodellek MultiMesh-ben; sziklák a sziklafoltokra. Kis poligonszám (egy fa kb. 72 háromszög). | Low-poly stílus, kevésbé festői. A hídmodellek meglétét letöltés után ellenőrizni kell. |
| **Quaternius Stylized Nature MegaKit** ([quaternius.com](https://quaternius.com/packs/stylizednaturemegakit.html), [Godot Asset Store](https://store.godotengine.org/asset/quaternius/stylized-nature-megakit/)) | „Ghibli-stílusú” fák, sziklák, bokrok, fű; a levelek 7 változatban cserélhetők | CC0 | glTF; Asset Store, min. 4.2.2 | Festőibb, közelebb áll a lapképek hangulatához. | Az ingyenes változat csak a modellek egy része. A szélben ringó levél-shader csak a fizetős „source” változatban van, a szelet magunknak kell megírni. |
| **Renka – Stylized Toon Water** ([itch.io](https://renka-exe.itch.io/godot-stylized-toon-water)) | Vízshader: mélységfüggő szín, parti hab, hullámgyűrűk, csúszó habháló; terep- és sziklashader | MIT | **4.7.2 Forward+-on tesztelve** | A mi vizünkből hiányzó elemek: parti hab a mélységtextúrából, mélységszín, hullámzás. | Nagyon friss (5 napos), rajzfilmes stílus; a színeket a festett lapokhoz kell hangolni. A hullámzó csúcsok nem mozdíthatják a partvonalat, ezért a csúcshullámzást ki kell kapcsolni. |
| **Boids (2D/3D flocking)** ([Asset Library](https://godotengine.org/asset-library/asset/3284)) | Madár- és rajmozgás | MIT | 4.3+ | „Élő” háttéranimáció: időnként madárraj húz át a térképen. A terepet nem érinti. | 0.1.2-es verzió; a figurák fölött zavaró lehet, ezért ritkán és magasan kell repülniük. |
| **Sky3D** ([Asset Library](https://godotengine.org/asset-library/asset/5167), [GitHub](https://github.com/TokisanGames/Sky3D)) | Napszakváltás: nap- és holdpálya, felhők, köd | MIT | 4.3+ | A kalandhoz kötött hangulat (éjszaka, köd) a napfény irányán és színén keresztül. | Felülnézetből az égbolt nem látszik, csak a fény hasznos. A felhőárnyékot nem adja, azt külön kell megoldani. |
| **Simple Grass Textured** ([Asset Library](https://godotengine.org/asset-library/asset/1623), [GitHub](https://github.com/IcterusGames/SimpleGrassTextured)) | Fű és apró növények, szélben | MIT | 4.0+ (2.1.0) | A shadere és a fűmeshe átvehető a saját MultiMesh-ünkbe. | Szerkesztőben festő eszköz (StaticBody3D-t kér); a mi kódból épülő lapjainkhoz csak a shadere és a meshe kell. |

## Megvizsgált, de nem ajánlott

| Név | Licenc | Miért nem |
|---|---|---|
| Terrain3D ([GitHub](https://github.com/TokisanGames/Terrain3D)), v1.1.0, Godot 4.5–4.8 | MIT | Nagy, egybefüggő terepekhez készült, régiókban dolgozik. A mi elforgatott, hatszögekből álló lapjainkhoz túl nagy, és a pontos lapillesztést nehezítené. |
| Waterways .NET ([Asset Library](https://godotengine.org/asset-library/asset/2607)) | MIT | A Godot .NET (C#) buildjét igényli; a mi buildünk a sima. Az eredeti Waterways csak Godot 3-ra van. Az áramlástérkép-sütés ötlete átvehető. |
| ProtonScatter ([GitHub](https://github.com/hungryproton/scatter)) | MIT | Kiváló, de szerkesztőbeli, alakzat-alapú szóró. A mi maszkalapú, determinisztikus szórásunk egyszerűbb, és a lapkódhoz kötött. |
| Spatial Gardener ([GitHub](https://github.com/dreadpon/godot_spatial_gardener)) | MIT | Kézi festő eszköz a szerkesztőben; a mi lapjaink kódból épülnek. |
| jess-hammer wind shader | MIT | 2D-s UV-forgató fragment shader, 3D modellekre nem alkalmas. |
| Stylized Fluffy Tree Shader (TheMIU) | nincs feltüntetett licenc | A licenc tisztázatlan; az ötlet (billboard-levélcsomók és fresnel) saját shaderben megvalósítható. |
| GameIdea – River & Waterfall | saját licenc, újraterjesztés tilos | Nem nyílt licenc. |

## Mitől „buta” most az animáció, és mi segít rajta

| Most | Javítás | Forrás |
|---|---|---|
| Az egész fa egy darabban, szinuszosan leng | Rétegzett szél: a törzs alig mozog, az ágak lassan, a levelek gyorsan rezegnek; széllökéshullámok vonulnak végig a térképen (világkoordinátás zaj) | saját shader; a minta a Quaternius „source” levélshadere |
| Gömb- és kúpkorona | Valódi famodellek több fajtával és méretben | Kenney vagy Quaternius (CC0) |
| A víz csak csillog | Áramlásirány a meder mentén, parti hab, mélységszín, apró hullámgyűrűk | Renka (MIT) shadere vagy annak elvei |
| A tájban semmi nem mozog | Fűhullámzás, madárraj, felhőárnyék, köd a völgyben, szentjánosbogarak éjjel | Simple Grass shader (MIT), Boids (MIT), beépített GPUParticles3D és saját felhőárnyék-shader |

**Kötelező szabály:** a terep, a mezők és a partvonal semmilyen effekttől nem mozdulhat. Hullámzó csúcs és köd csak a víz vagy a levegő rétegén lehet.

## Beépítve (400A, procedurális stílus)

- **Fák és sziklák:** Kenney Nature Kit GLB-k (`jime3d/thirdparty/kenney_nature/`, CC0). Futás közben töltődnek be (`GLTFDocument`), ezért nincs szükség a szerkesztőre vagy importra. A felületek anyagnév szerint kapnak színt: a lomb a lapkép színét kapja a fa helyén, a kéreg és a nyírfa tompított, a sziklák a lapkép szürkéit.
- **Szél:** `shaders/wind_model.gdshader` (saját). A talppont áll, az ágak a magasság négyzetével hajlanak, a levelek gyorsan rezegnek. A lökéshullámot a Simple Grass Textured `wind_pattern.png` mintája adja világkoordinátában, így a lökés végigvonul a térképen.
- **Fű:** `shaders/grass.gdshader`, a Simple Grass Textured (MIT) szélmodelljéből, a licencfejléccel. A fűcsomó 6 kifelé dőlő lap, hogy felülnézetből is csomónak látsszon. Csak a fű/rét anyagon nő, ösvényen, sziklán, vízen és lomb alatt nem.
- **Víz:** a Renka-csomagot nem sikerült automatikusan letölteni (itch.io), ezért az elveit saját kódban valósítottam meg a `water.gdshader` procedurális ágában. Ezek: mélységszín a maszk elmosott mipmapjéből, a part mentén lüktető hab, a meder irányában áramló minta (flowmap, két félfázisú réteg), hullámgyűrűk. A partvonal a torzítatlan maszkból jön, ezért áll. Kézzel letölthető: https://renka-exe.itch.io/godot-stylized-toon-water
- **Hidak:** a `tile.json` `props` kulcsával bármely modell elhelyezhető. A 400A lapon a híd romos, két fél részből áll, ezért oda nem tettem ép Kenney-hidat, mert az megváltoztatná a lap jelentését.
- Licencek és források: `jime3d/thirdparty/README.md`.

## Kipróbálva, de elvetve

- **Fotóalapú fák (Poly Haven, CC0):** a `tools/fetch_polyhaven.py` letöltötte a modelleket a `jime3d/thirdparty/polyhaven/` mappába (kb. 250 MB), a `jime3d/tools/bake_impostors.gd` 16 irányú impostor-atlaszt sütött belőlük. A festett lapon idegennek és fakónak hatottak, a fenyőcsemeték felülről ritkák voltak. A felhasználó az irányt elvetette; a kód és az assetek megmaradtak, de nincsenek használatban.
- **Jelenlegi irány:** dombormű stílus (`README-3D.md`, „Új lap 3D assetként” 5. pont). Külső modell nem kell hozzá, csak a `wind_pattern.png` a lombringáshoz.
