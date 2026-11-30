"""The game's 3D battle map as glTF for the Godot view (jime3d): boards with their surroundings, and terrain pieces.

    python tools/export_battle_3d.py            # writes data/3d/battle/*.glb and index.json

Battle scenes (level5 forest, level6 rock, level7 town): under ArtAssets/BattleBoardGeometry each board has a group
(Board-<env> = Board1, Board-<env> (1) = Board2) with the board itself, its edges and the set dressing around it.
Terrain pieces: root prefabs of resources.assets that have a TokenSwitchDust child (Bush, Boulder, Wall...); the game
places one at a terrain node, turned like the node.

Axes. Unity is left-handed, y up; the game world of a battle lies in x, y with -z towards the camera, and both
ArtAssets and the terrain prefabs are rotated -90 deg about x into it. Godot (right-handed, y up) uses
(x, y)world -> (x, 0, -y): an object-local point (x, y, z) becomes (x, y, -z), a world point (x, y, z) becomes
(x, -z, -y). Static-batched renderers ("Combined Mesh (root: scene)") already hold world positions.
"""

import io
import json
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from deps import ensure  # noqa: E402
ensure("numpy", "UnityPy", "Pillow")
import numpy as np  # noqa: E402
import UnityPy  # noqa: E402
from PIL import Image  # noqa: E402
from UnityPy.helpers.MeshHelper import MeshHandler  # noqa: E402
from game_path import game_data  # noqa: E402

GAME_DATA = game_data()
OUT = Path(__file__).resolve().parent.parent / "data" / "3d" / "battle"
SCENES = {"level5": "forest", "level6": "rock", "level7": "town"}
# TokenTypes -> 3D prefab; Terrain_Stream has none (the game draws rivers with the board's edge pieces)
TEMPLATES = {
    "Terrain_Bushes": "Bush", "Terrain_Rocks": "Boulder", "Terrain_Fog": "Fog", "Terrain_Pit": "Chasm",
    "Terrain_Fire": "CampFire", "Terrain_Statue": "Statue", "Terrain_Rubble": "Rubble", "Terrain_Web": "Webs",
    "Terrain_Fountain": "Fountain", "Terrain_Pond": "Pond", "Terrain_Barrel": "Barrels", "Terrain_Table": "Table",
    "Terrain_Log": "Log", "Terrain_Elevation": "Elevation", "Terrain_Chest": "Chest",
    "Terrain_Barricade": "Barricade", "Terrain_Wall": "Wall", "Terrain_Trench": "Trench", "Terrain_Fence": "Fence",
}
# The game's 2D terrain tokens (resources.assets textures) -> TokenTypes
TOKEN_TEXTURES = {
    "0_Bushes": "Terrain_Bushes", "1_Rocks": "Terrain_Rocks", "2_Barrels": "Terrain_Barrel",
    "3_Tables": "Terrain_Table", "4_Pits": "Terrain_Pit", "5_Fog": "Terrain_Fog", "6_Walls": "Terrain_Wall",
    "7_Streams": "Terrain_Stream", "8_Statue": "Terrain_Statue", "9_Fire": "Terrain_Fire", "10_Log": "Terrain_Log",
    "11_Elevation": "Terrain_Elevation", "12_Rubble": "Terrain_Rubble", "13_Web": "Terrain_Web",
    "14_Trench": "Terrain_Trench", "15_Fountain": "Terrain_Fountain", "16_Pond": "Terrain_Pond",
    "17_Fence": "Terrain_Fence", "18_Barricade": "Terrain_Barricade", "19_Chest": "Terrain_Chest",
}
MAP_TERRAIN = Path(__file__).resolve().parent.parent / "data" / "map" / "terrain"   # for the 2D map (map_view)
# no 3D piece (Fog is particles only): the face of the 2D token, laid flat on the board
FLAT_TOKENS = ("Terrain_Fog", "Terrain_Stream")
BOARD_TEXTURES = {"Grass": "JIME_Battleboard_Grass-Full", "Quarry": "JIME_Battleboard_Cave",
                  "Town": "JIME_Battleboard_Rocks_BS"}
CUTOUT_RE = re.compile(r"vegetation|grass|leaf|leaves|plant|foliage|web|cutout|fern|tree|bush", re.I)
SKIP_RE = re.compile(r"glow|shadow|lightshaft|fx|particle|plane_bg|darken|vignette", re.I)
LOCAL = np.diag([1.0, 1.0, -1.0])
WORLD = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, -1.0, 0]])


def trs(t):
    """Unity Transform -> 4x4 local matrix."""
    x, y, z, w = (t.m_LocalRotation.x, t.m_LocalRotation.y, t.m_LocalRotation.z, t.m_LocalRotation.w)
    r = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                  [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                  [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    s = t.m_LocalScale
    m = np.eye(4)
    m[:3, :3] = r * np.array([s.x, s.y, s.z])
    m[:3, 3] = (t.m_LocalPosition.x, t.m_LocalPosition.y, t.m_LocalPosition.z)
    return m


def components(go):
    out = []
    for c in go.m_Component:
        ptr = c.component if hasattr(c, "component") else c
        try:
            out.append(ptr.read())
        except Exception:
            continue
    return out


def transform_of(go):
    for c in components(go):
        if type(c).__name__ == "Transform":
            return c
    return None


class Exporter:
    """Collects meshes from Unity renderers into one glTF scene, merged per material."""

    def __init__(self):
        self.meshes = {}      # mesh path_id -> (positions, normals, uv, [triangles per submesh])
        self.groups = {}      # material key -> {"mat": material, "pos": [], "nrm": [], "uv": [], "idx": [], "n": 0}
        self.textures = {}    # texture path_id -> PNG bytes
        self.skipped = set()

    def mesh(self, ptr):
        key = (getattr(ptr.assetsfile, "name", ""), ptr.file_id, ptr.path_id)
        if key not in self.meshes:
            m = ptr.read()
            h = MeshHandler(m)
            h.process()
            pos = np.array(h.m_Vertices, dtype=np.float64).reshape(-1, 3)
            nrm = self.channel(h.m_Normals, len(pos), 3)
            uv = self.channel(h.m_UV0, len(pos), 2)
            tris = [np.array(t, dtype=np.int64).reshape(-1, 3) for t in h.get_triangles()]
            self.meshes[key] = (m.m_Name, pos, nrm, uv, tris)
        return self.meshes[key]

    @staticmethod
    def channel(values, count, keep):
        """Vertex channel as (count, keep); some meshes store more components per vertex (e.g. 4D normals)."""
        if not values or not count:
            return None
        arr = np.array(values, dtype=np.float64).reshape(-1)
        if arr.size % count:
            return None
        return arr.reshape(count, -1)[:, :keep]

    def add_renderer(self, renderer, mesh_ptr, matrix, convert, rename=None):
        """matrix: renderer -> export frame (ignored for static-batched meshes, which hold world positions)."""
        name, pos, nrm, uv, tris = self.mesh(mesh_ptr)
        batch = getattr(renderer, "m_StaticBatchInfo", None)
        first, count = (batch.firstSubMesh, batch.subMeshCount) if batch is not None and batch.subMeshCount else (0, 0)
        if name.startswith("Combined Mesh"):
            submeshes = list(range(first, first + count))
            lin, off = np.eye(3), np.zeros(3)
        else:
            submeshes = list(range(len(tris)))
            lin, off = matrix[:3, :3], matrix[:3, 3]
        lin = convert @ lin
        off = convert @ off
        normal_mat = np.linalg.inv(lin).T
        for slot, sub in enumerate(submeshes):
            if sub >= len(tris) or slot >= len(renderer.m_Materials):
                continue
            mat_ptr = renderer.m_Materials[slot]
            if not mat_ptr.path_id:
                continue
            mat = mat_ptr.read()
            if SKIP_RE.search(mat.m_Name):
                self.skipped.add(mat.m_Name)
                continue
            t = tris[sub]
            used, inverse = np.unique(t.reshape(-1), return_inverse=True)
            key = rename or (mat.assets_file.name, mat_ptr.path_id)
            g = self.groups.setdefault(key, {"mat": mat, "name": rename or mat.m_Name,
                                             "pos": [], "nrm": [], "uv": [], "idx": [], "n": 0})
            p = pos[used] @ lin.T + off
            n = (nrm[used] @ normal_mat.T) if nrm is not None else np.tile([0.0, 1.0, 0.0], (len(used), 1))
            n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)
            u = uv[used] if uv is not None else np.zeros((len(used), 2))
            scale, offset = self.tiling(mat)
            u = u * scale + offset
            g["pos"].append(p)
            g["nrm"].append(n)
            g["uv"].append(np.c_[u[:, 0], 1.0 - u[:, 1]])
            g["idx"].append(inverse.reshape(-1, 3)[:, ::-1] + g["n"])   # mirrored axes: flip the winding
            g["n"] += len(used)

    @staticmethod
    def tiling(mat):
        for name, env in mat.m_SavedProperties.m_TexEnvs:
            if name == "_MainTex":
                return np.array([env.m_Scale.x, env.m_Scale.y]), np.array([env.m_Offset.x, env.m_Offset.y])
        return np.ones(2), np.zeros(2)

    def add_tree(self, root, convert, frame, rename=None):
        """Every active MeshRenderer below root; frame: matrix from root's own space to the export frame."""
        def walk(t, parent):
            go = t.m_GameObject.read()
            if not go.m_IsActive:
                return
            m = parent @ trs(t)
            if SKIP_RE.search(go.m_Name) and go.m_Name != root.m_GameObject.read().m_Name:
                return
            comps = components(go)
            renderer = next((c for c in comps if type(c).__name__ == "MeshRenderer"), None)
            filt = next((c for c in comps if type(c).__name__ == "MeshFilter"), None)
            if renderer is not None and filt is not None and filt.m_Mesh.path_id and renderer.m_Enabled:
                self.add_renderer(renderer, filt.m_Mesh, m, convert, rename(go) if rename else None)
            for c in t.m_Children:
                walk(c.read(), m)
        for c in root.m_Children:
            walk(c.read(), frame)

    def texture_png(self, tex_ptr):
        key = (getattr(tex_ptr.assetsfile, "name", ""), tex_ptr.file_id, tex_ptr.path_id)
        if key not in self.textures:
            img = tex_ptr.read().image
            if img.width > 1024 or img.height > 1024:
                img.thumbnail((1024, 1024), Image.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, "PNG")
            self.textures[key] = buf.getvalue()
        return key

    def glb(self, path):
        """Writes the collected groups as one glTF 2.0 binary: one mesh, one primitive per material."""
        bin_parts, views, accessors, images, textures, materials, prims = [], [], [], [], [], [], []
        offset = 0
        image_index = {}

        def add_view(data, target=None):
            nonlocal offset
            pad = (-len(data)) % 4
            view = {"buffer": 0, "byteOffset": offset, "byteLength": len(data)}
            if target:
                view["target"] = target
            views.append(view)
            bin_parts.append(data + b"\0" * pad)
            offset += len(data) + pad
            return len(views) - 1

        def add_accessor(arr, kind, comp, target):
            data = arr.astype(np.uint32 if comp == 5125 else np.float32).tobytes()
            acc = {"bufferView": add_view(data, target), "componentType": comp, "count": len(arr) if kind != "SCALAR"
                   else arr.size, "type": kind}
            if kind == "VEC3" and comp == 5126:
                acc["min"] = arr.min(axis=0).tolist()
                acc["max"] = arr.max(axis=0).tolist()
            accessors.append(acc)
            return len(accessors) - 1

        for key, g in self.groups.items():
            if not g["idx"]:
                continue
            mat = g["mat"]
            gm = {"name": g["name"], "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": 1.0}}
            tex_ptr = next((env.m_Texture for name, env in mat.m_SavedProperties.m_TexEnvs
                            if name == "_MainTex" and env.m_Texture.path_id), None)
            color = next((c for name, c in mat.m_SavedProperties.m_Colors if name == "_Color"), None)
            if color is not None:
                gm["pbrMetallicRoughness"]["baseColorFactor"] = [min(1.0, color.r), min(1.0, color.g),
                                                                 min(1.0, color.b), 1.0]
            if tex_ptr is not None:
                try:
                    tkey = self.texture_png(tex_ptr)
                except Exception as e:
                    print(f"  textúra nem olvasható ({mat.m_Name}): {e}")
                    tkey = None
                if tkey is not None:
                    if tkey not in image_index:
                        images.append({"bufferView": add_view(self.textures[tkey]), "mimeType": "image/png"})
                        textures.append({"source": len(images) - 1, "sampler": 0})
                        image_index[tkey] = len(textures) - 1
                    gm["pbrMetallicRoughness"]["baseColorTexture"] = {"index": image_index[tkey]}
            shader_name = ""
            try:
                shader_name = mat.m_Shader.read().m_Name
            except Exception:
                pass
            if CUTOUT_RE.search(mat.m_Name) or CUTOUT_RE.search(shader_name):
                gm["alphaMode"] = "MASK"
                gm["alphaCutoff"] = 0.5
                gm["doubleSided"] = True
            materials.append(gm)
            pos = np.concatenate(g["pos"])
            prims.append({
                "attributes": {"POSITION": add_accessor(pos, "VEC3", 5126, 34962),
                               "NORMAL": add_accessor(np.concatenate(g["nrm"]), "VEC3", 5126, 34962),
                               "TEXCOORD_0": add_accessor(np.concatenate(g["uv"]), "VEC2", 5126, 34962)},
                "indices": add_accessor(np.concatenate(g["idx"]).reshape(-1), "SCALAR", 5125, 34963),
                "material": len(materials) - 1})
        doc = {"asset": {"version": "2.0", "generator": "gyuruk export_battle_3d"},
               "scene": 0, "scenes": [{"nodes": [0]}],
               "nodes": [{"name": path.stem, "mesh": 0}] if prims else [{"name": path.stem}],
               "buffers": [{"byteLength": offset}], "bufferViews": views, "accessors": accessors,
               "materials": materials, "samplers": [{"magFilter": 9729, "minFilter": 9987}]}
        if prims:
            doc["meshes"] = [{"name": path.stem, "primitives": prims}]
        if images:
            doc["images"], doc["textures"] = images, textures
        js = json.dumps(doc, separators=(",", ":")).encode()
        js += b" " * ((-len(js)) % 4)
        binary = b"".join(bin_parts)
        out = struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(binary))
        out += struct.pack("<II", len(js), 0x4E4F534A) + js + struct.pack("<II", len(binary), 0x004E4942) + binary
        path.write_bytes(out)
        verts = sum(g["n"] for g in self.groups.values())
        return {"materials": len(materials), "vertices": int(verts), "bytes": len(out)}


def export_templates(index):
    env = UnityPy.load(str(GAME_DATA / "resources.assets"))
    wanted = set(TEMPLATES.values())
    roots = {}
    for obj in env.objects:
        if obj.type.name != "Transform":
            continue
        t = obj.read()
        if t.m_Father.path_id:
            continue
        name = t.m_GameObject.read().m_Name
        kids = [c.read().m_GameObject.read().m_Name for c in t.m_Children]
        if name in wanted and any(k.startswith("TokenSwitchDust") for k in kids):
            roots[name] = t
    for token, prefab in TEMPLATES.items():
        root = roots.get(prefab)
        if root is None:
            print("nincs sablon:", prefab)
            continue
        ex = Exporter()
        ex.add_tree(root, LOCAL, np.eye(4))
        if not ex.groups:
            print("nincs mesh:", prefab)
            continue
        info = ex.glb(OUT / f"terrain_{prefab.lower()}.glb")
        index["terrain"][token] = {"file": f"terrain_{prefab.lower()}.glb", **info}
        print(token, prefab, info)


def export_fire(index):
    """CampFire's flame (its FX are particles, left out of the mesh export): the Fire01 flipbook (8 x 4, additive)
    and the Light-Campfire point light, for the Godot view to rebuild."""
    env = UnityPy.load(str(GAME_DATA / "resources.assets"))
    for obj in env.objects:
        if obj.type.name == "Texture2D" and obj.peek_name() == "Fire01":
            # opaque black background: alpha = brightness, colour / brightness gives the same additive light
            # but leaves the background transparent (sprites rendered on a transparent background)
            px = np.asarray(obj.read().image.convert("RGB")).astype(np.float64) / 255.0
            lum = px.max(axis=2, keepdims=True)
            rgb = np.where(lum > 1e-3, px / np.maximum(lum, 1e-3), 0.0)
            out = np.concatenate([rgb, lum], axis=2)
            Image.fromarray(np.round(out * 255).astype(np.uint8), "RGBA").save(OUT / "fx_fire.png")
            index["fire"] = {"texture": "fx_fire.png", "frames": [8, 4], "core_color": [1.0, 0.907, 0.603],
                             "light": {"color": [1.0, 0.366, 0.081], "range": 2.03, "intensity": 6.94,
                                       "height": 0.52}}
            print("tűz: fx_fire.png")
            return


def export_terrain_rotations(index):
    """Scenario prefabs ("2_Bandit Fort"...): terrain node name -> z rotation in degrees, for event files written
    before bridge 1.3 (which reports "rot" itself). Also the faces of the 2D terrain tokens with their size."""
    env = UnityPy.load(str(GAME_DATA / "resources.assets"))
    MAP_TERRAIN.mkdir(parents=True, exist_ok=True)
    sizes = {}
    for obj in env.objects:
        if obj.type.name != "Transform":
            continue
        t = obj.read()
        if t.m_Father.path_id:
            continue
        name = t.m_GameObject.read().m_Name
        if not re.match(r"^\d+_", name):
            continue
        found = {}

        def walk(node, parent):
            m = parent @ trs(node)
            go_name = node.m_GameObject.read().m_Name
            if go_name.startswith("Terrain_") and not go_name.endswith("_Token") and go_name not in found:
                found[go_name] = round(float(np.degrees(np.arctan2(m[1, 0], m[0, 0]))), 2)
            if go_name.endswith("_Token"):
                token_size(node, m, sizes)
            for c in node.m_Children:
                walk(c.read(), m)
        for c in t.m_Children:
            walk(c.read(), np.eye(4))
        if found:
            index["terrain_rotations"][name] = found
    print("forgatókönyvek tereptárgyakkal:", len(index["terrain_rotations"]))
    tokens = {kind: {"file": f"{kind}.png", **sizes[kind]} for kind in sorted(sizes)}
    for kind in FLAT_TOKENS:
        if kind in tokens:
            file = f"token_{kind.removeprefix('Terrain_').lower()}.png"
            Image.open(MAP_TERRAIN / tokens[kind]["file"]).save(OUT / file)
            index["flat"][kind] = {"file": file, **sizes[kind]}
    (MAP_TERRAIN / "index.json").write_text(json.dumps({"version": 1, "units": "jime_world", "tokens": tokens},
                                                       ensure_ascii=False, indent=1), encoding="utf-8")
    print("2D tereptokenek mérettel:", len(tokens), "/", len(TOKEN_TEXTURES))


def token_size(node, matrix, sizes):
    """A scenario's 2D terrain quad (Terrain_X_Token): its texture's kind and its size on the board, in units."""
    comps = components(node.m_GameObject.read())
    renderer = next((c for c in comps if type(c).__name__ == "MeshRenderer"), None)
    filt = next((c for c in comps if type(c).__name__ == "MeshFilter"), None)
    if renderer is None or filt is None or not filt.m_Mesh.path_id or not renderer.m_Materials:
        return
    mat = renderer.m_Materials[0].read()
    tex = next((env.m_Texture for n, env in mat.m_SavedProperties.m_TexEnvs if n == "_MainTex"
                and env.m_Texture.path_id), None)
    if tex is None:
        return
    kind = TOKEN_TEXTURES.get(tex.read().m_Name)
    if kind is None or kind in sizes:
        return
    h = MeshHandler(filt.m_Mesh.read())
    h.process()
    pos = np.array(h.m_Vertices, dtype=np.float64).reshape(-1, 3)
    nrm = Exporter.channel(h.m_Normals, len(pos), 3)
    uv = Exporter.channel(h.m_UV0, len(pos), 2)
    if nrm is None or uv is None:
        return
    scale = np.array([np.linalg.norm(matrix[:3, 0]), np.linalg.norm(matrix[:3, 1])])
    img, (w, h_) = token_face(pos[:, :2] * scale, nrm, uv, h.get_triangles(), tex.read().image)
    img.save(MAP_TERRAIN / f"{kind}.png")
    sizes[kind] = {"width": round(w, 4), "height": round(h_, 4)}


def token_face(xy, nrm, uv, submeshes, texture, ppu=128):
    """The token is a thick rounded slab; its face towards the camera (normal -z) as the game shows it: the face
    triangles drawn with their UVs. -> (RGBA image, image up = +y; (width, height) in units)."""
    face = nrm[:, 2] < -0.9
    tris = [t for sub in submeshes for t in np.array(sub, dtype=np.int64).reshape(-1, 3) if face[t].all()]
    lo, hi = xy[face].min(axis=0), xy[face].max(axis=0)
    size = hi - lo
    w, h = int(np.ceil(size[0] * ppu)), int(np.ceil(size[1] * ppu))
    tex = np.asarray(texture.convert("RGBA"))
    th, tw = tex.shape[:2]
    out = np.zeros((h, w, 4), dtype=np.uint8)
    jj, ii = np.mgrid[0:h, 0:w]
    px = lo[0] + (ii + 0.5) / ppu
    py = hi[1] - (jj + 0.5) / ppu
    for t in tris:
        (x0, y0), (x1, y1), (x2, y2) = xy[t]
        det = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(det) < 1e-12:
            continue
        a = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) / det
        b = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) / det
        c = 1 - a - b
        inside = (a >= -1e-6) & (b >= -1e-6) & (c >= -1e-6)
        if not inside.any():
            continue
        u = a[inside] * uv[t[0], 0] + b[inside] * uv[t[1], 0] + c[inside] * uv[t[2], 0]
        v = a[inside] * uv[t[0], 1] + b[inside] * uv[t[1], 1] + c[inside] * uv[t[2], 1]
        sx = np.clip(np.round(u * (tw - 1)).astype(int), 0, tw - 1)
        sy = np.clip(np.round((1 - v) * (th - 1)).astype(int), 0, th - 1)
        out[inside] = tex[sy, sx]
        out[inside, 3] = 255
    return Image.fromarray(out), (float(size[0]), float(size[1]))


def export_scenes(index):
    for level, env_name in SCENES.items():
        env = UnityPy.load(str(GAME_DATA / level))
        geometry = None
        for obj in env.objects:
            if obj.type.name == "GameObject" and obj.peek_name() == "BattleBoardGeometry":
                geometry = transform_of(obj.read())
        if geometry is None:
            print("nincs BattleBoardGeometry:", level)
            continue
        chain = []
        p = geometry
        while p is not None:
            chain.append(p)
            p = p.m_Father.read() if p.m_Father.path_id else None
        world = np.eye(4)
        for t in reversed(chain):
            world = world @ trs(t)
        for group_ptr in geometry.m_Children:
            group = group_ptr.read()
            name = group.m_GameObject.read().m_Name
            board = "board2" if name.endswith("(1)") else "board1"
            ex = Exporter()
            ex.add_tree(group, WORLD, world @ trs(group),
                        rename=lambda go: "BoardGround" if re.match(r"^BB_\d+$", go.m_Name) else None)
            info = ex.glb(OUT / f"{env_name}_{board}.glb")
            index["scenes"].setdefault(env_name, {})[board] = {"file": f"{env_name}_{board}.glb", **info}
            print(level, env_name, board, info, "kihagyott anyagok:", sorted(ex.skipped))


def export_board_skins(index):
    env = UnityPy.load(str(GAME_DATA / "sharedassets5.assets"))
    for obj in env.objects:
        if obj.type.name != "Texture2D":
            continue
        name = obj.peek_name()
        skin = next((s for s, t in BOARD_TEXTURES.items() if t == name), None)
        if skin:
            obj.read().image.convert("RGB").save(OUT / f"skin_{skin.lower()}.png")
            index["skins"][skin] = f"skin_{skin.lower()}.png"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    index = {"version": 1, "axes": "godot: (x, y)world -> (x, 0, -y), y up",
             "board_centres": [[0.0, 0.0], [10.0, 0.0]], "board_size": 10.0,
             "scenes": {}, "terrain": {}, "skins": {}, "terrain_rotations": {}, "flat": {}}
    export_board_skins(index)
    export_templates(index)
    export_fire(index)
    export_terrain_rotations(index)
    export_scenes(index)
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    print("kész:", OUT / "index.json")


if __name__ == "__main__":
    main()
