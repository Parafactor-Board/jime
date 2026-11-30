class_name TileBuilder
extends RefCounted
## Egy lap 3D csomópontja az elrendezés egy eleméből.
##
## Lap-lokális koordináta: (x, y) a bővítmény hexes-keretében (y fel). 3D-ben: (x, h, -y), a lap
## csomópontja pedig (pos.x, 0, -pos.y) helyen, rotation.y = rotation_deg (lásd docs/3d-architecture.md).
## Mód: "3d" (van jime3d/tiles/<kód>/tile.json), "2d" (sík lapkép = az eredeti 2D lap), "hex" (nincs kép).

const HEX_R := 1.0189
const NEIGHBOUR := 1.7648
const GROUND_SHADER := preload("res://shaders/ground.gdshader")
const GROUND_PROC_SHADER := preload("res://shaders/ground_proc.gdshader")
const WATER_SHADER := preload("res://shaders/water.gdshader")
const TREE_SHADER := preload("res://shaders/tree.gdshader")
const WIND_SHADER := preload("res://shaders/wind_model.gdshader")
const GRASS_SHADER := preload("res://shaders/grass.gdshader")
const MODEL_DIR := "thirdparty/kenney_nature"
const MODEL_SETS := {
	"deciduous": ["tree_detailed", "tree_oak", "tree_default", "tree_fat", "tree_tall", "tree_detailed_dark", "tree_oak_dark"],
	"autumn": ["tree_detailed_fall", "tree_oak_fall", "tree_default_fall"],
	"conifer": ["tree_pineRoundA", "tree_pineRoundB", "tree_pineRoundC", "tree_pineDefaultA", "tree_pineDefaultB",
		"tree_pineTallA_detailed", "tree_pineTallB_detailed"],
	"rock_small": ["rock_smallA", "rock_smallB", "rock_smallC", "rock_smallD", "rock_smallE", "stone_smallA",
		"stone_smallB", "stone_smallC"],
	"rock_large": ["rock_largeA", "rock_largeB", "rock_largeC", "rock_tallA", "rock_tallB", "stone_largeA"],
	"bush": ["plant_bush", "plant_bushSmall", "plant_bushLarge", "plant_bushDetailed"],
}
const IMPOSTOR_SHADER := preload("res://shaders/impostor.gdshader")
## Üres lista: ott a festett fa marad (a Poly Haven fenyőcsemetéi felülről ritkás, száraz foltok).
const IMPOSTOR_SETS := {
	"deciduous": ["tree_small_02"],
	"autumn": ["tree_small_02"],
	"conifer": [],
}
const LEAF_GREEN := Color(0.26, 0.36, 0.12)
const PBR_ROCKS := ["rock_moss_set_01", "rock_moss_set_02", "rock_07", "rock_09"]
const BARK := Color(0.30, 0.22, 0.14)
const BIRCH := Color(0.58, 0.54, 0.46)
const MOSS := Color(0.27, 0.34, 0.12)

static var _images := {}
static var _textures := {}
static var _species := {}
static var _models := {}
static var _grass_mesh: ArrayMesh


static func load_image(path: String) -> Image:
	if _images.has(path):
		return _images[path]
	var img: Image = null
	if FileAccess.file_exists(path):
		img = Image.load_from_file(path)
		if img != null and img.is_compressed():
			img.decompress()
	_images[path] = img
	return img


static func texture_of(path: String) -> Texture2D:
	if _textures.has(path):
		return _textures[path]
	var img := load_image(path)
	var tex: Texture2D = null
	if img != null:
		var copy := img.duplicate() as Image
		copy.generate_mipmaps()
		tex = ImageTexture.create_from_image(copy)
	_textures[path] = tex
	return tex


static func clear_cache() -> void:
	_images.clear()
	_textures.clear()


static func load_manifest(project_dir: String, code: String) -> Variant:
	var path := project_dir.path_join("tiles").path_join(code).path_join("tile.json")
	if not FileAccess.file_exists(path):
		return null
	var m = JSON.parse_string(FileAccess.get_file_as_string(path))
	return m if typeof(m) == TYPE_DICTIONARY else {}


## A lap geometriája és mintavételezője.
class Geo:
	var hexes := PackedVector2Array()
	var spaces := PackedVector2Array()  # a játék mezőhorgonyai (layout "spaces")
	var pads := PackedVector2Array()    # figurahelyek: itt sík és 0 magas a terep
	var pad_source := "hexes"
	var uv_tf := Transform2D()        # local = uv_tf * (u, v)
	var uv_inv := Transform2D()
	var has_uv := false
	var height_img: Image
	var mask_img: Image
	var albedo_img: Image
	var mat_img: Image                # procedurális stílus: R fű, G föld, B szikla, A út
	var foliage_extra: Image          # procedurális stílus: az automatikus lombmaszk a kézi mellé
	var tree_img: Image               # kézi fa-területek (tools/tree_areas_from_marks.py): R fa, G fenyő
	var amp := 0.0
	var river := 0.0
	var rock_amp := 0.0
	var pad_r := 0.4
	var pad_blend := 0.28
	var edge_blend := 0.22
	var outer := []                   # [Vector2, Vector2] külső élek

	func _init(entry: Dictionary) -> void:
		for h in entry.hexes:
			hexes.append(Vector2(float(h[0]), float(h[1])))
		for s in entry.get("spaces", []):
			spaces.append(Vector2(float(s[0]), float(s[1])))
		pads = hexes
		var uv = entry.get("uv")
		if uv != null:
			var a = uv.a
			uv_tf = Transform2D(Vector2(a[0][0], a[1][0]), Vector2(a[0][1], a[1][1]), Vector2(uv.t[0], uv.t[1]))
			uv_inv = uv_tf.affine_inverse()
			has_uv = true
		_find_outer_edges()

	static func corner(c: Vector2, k: int) -> Vector2:
		var a := deg_to_rad(30.0 + 60.0 * k)
		return c + HEX_R * Vector2(cos(a), sin(a))

	func _find_outer_edges() -> void:
		for c in hexes:
			for k in 6:
				var a := deg_to_rad(60.0 + 60.0 * k)
				var n := c + NEIGHBOUR * Vector2(cos(a), sin(a))
				var shared := false
				for o in hexes:
					if o.distance_to(n) < 0.1:
						shared = true
						break
				if not shared:
					outer.append([corner(c, k), corner(c, k + 1)])

	## Godot UV (v lefelé) a lap-lokális pontra.
	func uv_of(p: Vector2) -> Vector2:
		var q := uv_inv * p
		return Vector2(q.x, 1.0 - q.y)

	static func sample(img: Image, uv: Vector2, channel: int) -> float:
		var w := img.get_width()
		var h := img.get_height()
		var x := clampf(uv.x * w - 0.5, 0.0, w - 1.001)
		var y := clampf(uv.y * h - 0.5, 0.0, h - 1.001)
		var x0 := int(x)
		var y0 := int(y)
		var fx := x - x0
		var fy := y - y0
		var c00: float = img.get_pixel(x0, y0)[channel]
		var c10: float = img.get_pixel(x0 + 1, y0)[channel]
		var c01: float = img.get_pixel(x0, y0 + 1)[channel]
		var c11: float = img.get_pixel(x0 + 1, y0 + 1)[channel]
		return lerpf(lerpf(c00, c10, fx), lerpf(c01, c11, fx), fy)

	func nearest_centre(p: Vector2) -> float:
		var d := INF
		for c in hexes:
			d = minf(d, c.distance_to(p))
		return d

	func nearest_pad(p: Vector2) -> float:
		var d := INF
		for c in pads:
			d = minf(d, c.distance_to(p))
		return d

	## Lapkép-pixel -> lap-lokális pont (u = px / w, v = 1 - py / h).
	func local_of_px(px: Vector2, size: Vector2) -> Vector2:
		return uv_tf * Vector2(px.x / size.x, 1.0 - px.y / size.y)

	## Figurahelyek: tile.json figure_spots_px (kézi) > a játék Space pontjai > hatszögközepek.
	func choose_pads(manifest, img: Image) -> String:
		var spots = manifest.get("figure_spots_px") if manifest is Dictionary else null
		if spots is Array and not spots.is_empty() and has_uv and img != null:
			pads = PackedVector2Array()
			for s in spots:
				pads.append(local_of_px(Vector2(float(s[0]), float(s[1])), Vector2(img.get_size())))
			pad_source = "kézi"
		elif not spaces.is_empty():
			pads = spaces
			pad_source = "játék"
		else:
			pads = hexes
			pad_source = "hatszögek"
		return pad_source

	func edge_distance(p: Vector2) -> float:
		var d := INF
		for e in outer:
			d = minf(d, p.distance_to(Geometry2D.get_closest_point_to_segment(p, e[0], e[1])))
		return d

	## Terepmagasság: a figurahelyek (pads) és a lap széle mindig 0 magasan, síkban.
	func height(p: Vector2) -> float:
		if not has_uv or (amp == 0.0 and river == 0.0 and rock_amp == 0.0):
			return 0.0
		var uv := uv_of(p)
		var h := 0.0
		if height_img != null and amp != 0.0:
			h += (sample(height_img, uv, 0) - 0.5) * 2.0 * amp
		if mask_img != null and river != 0.0:
			h -= river * smoothstep(0.3, 0.7, sample(mask_img, uv, 0))
		if mat_img != null and rock_amp != 0.0:
			h += rock_amp * smoothstep(0.2, 0.8, sample(mat_img, uv, 2))
		if h == 0.0:
			return 0.0
		var pad := 1.0 if pad_r + pad_blend <= 0.0 else smoothstep(pad_r, pad_r + pad_blend, nearest_pad(p))
		var edge := smoothstep(0.0, edge_blend, edge_distance(p))
		return h * pad * edge


## -> {"node": Node3D, "mode": String, "warnings": PackedStringArray, "pad_heights": Array}
static func build(entry: Dictionary, data_dir: String, project_dir: String, defaults: Dictionary,
		force_flat := false) -> Dictionary:
	var warnings := PackedStringArray()
	var code: String = entry.code
	var root := Node3D.new()
	root.name = "Tile_%s_%s" % [code, str(entry.id)]
	root.position = Vector3(float(entry.x), 0.0, -float(entry.y))
	root.rotation.y = deg_to_rad(float(entry.rotation_deg))

	var tex_path := data_dir.path_join("tiles").path_join("%s.png" % str(entry.get("texture", "Tile" + code)))
	var albedo := texture_of(tex_path)
	var geo := Geo.new(entry)
	var manifest = load_manifest(project_dir, code)
	var mode := "3d"
	if albedo == null or not geo.has_uv:
		mode = "hex"
		warnings.append("%s: nincs lapkép vagy UV-adat – egyszerű hatszögek" % code)
	elif manifest == null or force_flat:
		mode = "2d"
		if manifest == null:
			warnings.append("%s: nincs 3D asset (jime3d/tiles/%s/tile.json) – 2D lap" % [code, code])

	geo.choose_pads(manifest, load_image(tex_path))

	if mode == "hex":
		_add_hex_fallback(root, geo, code)
		return {"node": root, "mode": mode, "warnings": warnings, "geo": geo, "pad_heights": []}

	var opts: Dictionary = defaults.duplicate()
	if manifest != null:
		opts.merge(manifest, true)
	opts["_project_dir"] = project_dir
	var procedural := mode == "3d" and str(opts.get("style", "texture")) == "procedural"
	if procedural:
		geo.mat_img = load_image(data_dir.path_join("tiles/material/%s.png" % code))
		if geo.mat_img == null:
			procedural = false
			warnings.append("%s: nincs anyagtérkép (tools/make_material_map.py %s) – textúrás 3D" % [code, code])
	# hybrid: az eredeti festett lapkép a terepen (domborzat, részletnormál), rá fotó alapú fák és sziklák.
	var hybrid := mode == "3d" and str(opts.get("style", "texture")) == "hybrid"
	if hybrid:
		geo.mat_img = load_image(data_dir.path_join("tiles/material/%s.png" % code))
	opts["_hybrid"] = hybrid
	# relief: csak az eredeti festmény, domborműként (magasság: "height_map", pl. tools/height.py --relief);
	# semmilyen ráhelyezett modell, a víz a lapkép színével mozog.
	var relief := mode == "3d" and str(opts.get("style", "texture")) == "relief"
	if mode == "3d" and opts.has("albedo") and not procedural and not hybrid and not relief:
		var alt := data_dir.path_join(str(opts.albedo))
		if texture_of(alt) != null:
			tex_path = alt
			albedo = texture_of(alt)
		else:
			warnings.append("%s: nincs meg a 3D textúra (%s) – eredeti lapkép" % [code, alt])
	geo.albedo_img = load_image(tex_path)
	if mode == "3d":
		geo.height_img = load_image(data_dir.path_join("tiles/height/%s.png" % code))
		if opts.has("height_map"):
			var custom := load_image(data_dir.path_join(str(opts.height_map)))
			if custom != null:
				geo.height_img = custom
			else:
				warnings.append("%s: nincs meg a magasságtérkép (%s) – az alapértelmezett marad" % [code, opts.height_map])
		geo.mask_img = load_image(data_dir.path_join("tiles/masks/%s.png" % code))
		if geo.mask_img == null:
			geo.mask_img = load_image(data_dir.path_join("tiles/masks_auto/%s.png" % code))
		if geo.height_img == null:
			warnings.append("%s: nincs magasságtérkép – sík terep" % code)
		if geo.mask_img == null:
			warnings.append("%s: nincs víz/lomb maszk" % code)
		geo.tree_img = load_image(data_dir.path_join("tiles/trees/%s.png" % code))
		geo.amp = float(opts.get("relief_amplitude", 0.2))
		geo.river = float(opts.get("river_depth", 0.06)) if bool(opts.get("water", true)) else 0.0
		geo.pad_r = float(opts.get("pad_radius", 0.4))
		geo.pad_blend = float(opts.get("pad_blend", 0.28))
		geo.edge_blend = float(opts.get("edge_blend", 0.22))
		if procedural or hybrid:
			geo.rock_amp = float(opts.get("rock_height", 0.0)) if geo.mat_img != null else 0.0
			if bool(opts.get("foliage_auto", true)):
				geo.foliage_extra = load_image(data_dir.path_join("tiles/masks_auto/%s.png" % code))

	var steps := int(opts.get("grid_steps", 10)) if mode == "3d" else 1
	var ground := MeshInstance3D.new()
	ground.name = "Ground"
	ground.mesh = _hex_grid_mesh(geo, steps, false, 0.0)
	var mat := ShaderMaterial.new()
	if procedural:
		mat.shader = GROUND_PROC_SHADER
		mat.set_shader_parameter("mat_tex", texture_of(data_dir.path_join("tiles/material/%s.png" % code)))
		mat.set_shader_parameter("mask_tex", texture_of(_mask_path(data_dir, code)))
	else:
		mat.shader = GROUND_SHADER
		mat.set_shader_parameter("albedo_tex", albedo)
		if hybrid:
			mat.set_shader_parameter("detail_bump", float(opts.get("detail_bump", 1.0)))
		# relief: a magasságtérkép G csatornája a ringó lomb (csak RGB térképnél van ilyen).
		if relief and opts.has("height_map") and geo.height_img != null \
				and geo.height_img.get_format() != Image.FORMAT_L8:
			mat.set_shader_parameter("sway_tex", texture_of(data_dir.path_join(str(opts.height_map))))
			mat.set_shader_parameter("wind_pattern", texture_of(project_dir.path_join(
					"thirdparty/simplegrass/wind_pattern.png")))
			mat.set_shader_parameter("foliage_sway", float(opts.get("foliage_sway", 1.0)))
			mat.set_shader_parameter("torch_flicker", float(opts.get("torch_flicker", 1.0)))
	mat.set_shader_parameter("sepia", 0.0 if entry.get("explored", true) else 1.0)
	ground.material_override = mat
	root.add_child(ground)
	if (procedural or hybrid or relief) and float(opts.get("skirt_depth", 0.0)) > 0.0:
		_add_skirt(root, geo, float(opts.skirt_depth))

	if mode == "3d" and geo.mask_img != null and bool(opts.get("water", true)):
		var water_mesh := _hex_grid_mesh(geo, steps, true, float(opts.get("water_level", 0.012)))
		if water_mesh != null:
			var water := MeshInstance3D.new()
			water.name = "Water"
			water.mesh = water_mesh
			water.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
			var wm := ShaderMaterial.new()
			wm.shader = WATER_SHADER
			wm.set_shader_parameter("albedo_tex", albedo)
			wm.set_shader_parameter("mask_tex", texture_of(_mask_path(data_dir, code)))
			wm.set_shader_parameter("procedural", procedural)
			wm.set_shader_parameter("realism", 1.0 if hybrid or relief else 0.0)
			if relief:
				wm.set_shader_parameter("foam_amount", float(opts.get("water_foam", 0.0)))
			water.material_override = wm
			root.add_child(water)
	if mode == "3d" and geo.mask_img != null and bool(opts.get("trees", true)) and not relief:
		_add_trees(root, geo, code, opts, procedural or hybrid)
	if hybrid and geo.mask_img != null and geo.mat_img != null and bool(opts.get("rocks", true)):
		_add_rocks(root, geo, code, opts)
	if hybrid and geo.mask_img != null and geo.mat_img != null and bool(opts.get("grass", false)):
		_add_grass(root, geo, code, opts)
	if procedural and geo.mask_img != null:
		if bool(opts.get("rocks", true)):
			_add_rocks(root, geo, code, opts)
		if bool(opts.get("grass", true)):
			_add_grass(root, geo, code, opts)
	if mode == "3d" and opts.get("props") is Array and geo.albedo_img != null:
		_add_props(root, geo, opts.props, project_dir, Vector2(geo.albedo_img.get_size()), warnings, code)

	var extra := project_dir.path_join("tiles").path_join(code).path_join("extra.tscn")
	if mode == "3d" and FileAccess.file_exists(extra):
		var scene := load(extra) as PackedScene
		if scene != null:
			root.add_child(scene.instantiate())

	var pads := []
	for c in geo.pads:
		pads.append(geo.height(c))
	return {"node": root, "mode": mode, "warnings": warnings, "geo": geo, "pad_heights": pads}


static func _mask_path(data_dir: String, code: String) -> String:
	var manual := data_dir.path_join("tiles/masks/%s.png" % code)
	return manual if FileAccess.file_exists(manual) else data_dir.path_join("tiles/masks_auto/%s.png" % code)


## Hatszögenként 6 háromszög, mindegyik steps×steps részre osztva; a közös csúcsok indexe közös.
static func _hex_grid_mesh(geo: Geo, steps: int, water: bool, level: float) -> ArrayMesh:
	var index_of := {}
	var verts := PackedVector3Array()
	var uvs := PackedVector2Array()
	var wet := PackedFloat32Array()
	var indices := PackedInt32Array()
	for c in geo.hexes:
		for k in 6:
			var c1 := Geo.corner(c, k)
			var c2 := Geo.corner(c, k + 1)
			var grid := []
			for i in steps + 1:
				var row := []
				for j in i + 1:
					var p: Vector2 = c + (c1 - c) * (float(i) / steps) + (c2 - c1) * (float(j) / steps)
					var key := Vector2i(roundi(p.x * 10000.0), roundi(p.y * 10000.0))
					if not index_of.has(key):
						index_of[key] = verts.size()
						var uv := geo.uv_of(p)
						var h := level if water else geo.height(p)
						verts.append(Vector3(p.x, h, -p.y))
						uvs.append(uv)
						wet.append(Geo.sample(geo.mask_img, uv, 0) if water else 0.0)
					row.append(index_of[key])
				grid.append(row)
			for i in steps:
				for j in i + 1:
					var tris := [[grid[i][j], grid[i + 1][j], grid[i + 1][j + 1]]]
					if j < i:
						tris.append([grid[i][j], grid[i + 1][j + 1], grid[i][j + 1]])
					for tri in tris:
						if water and maxf(wet[tri[0]], maxf(wet[tri[1]], wet[tri[2]])) < 0.05:
							continue
						indices.append_array(PackedInt32Array(tri))
	if indices.is_empty():
		return null
	var normals := PackedVector3Array()
	normals.resize(verts.size())
	for t in range(0, indices.size(), 3):
		var a := verts[indices[t]]
		var n := (verts[indices[t + 1]] - a).cross(verts[indices[t + 2]] - a)
		if n.y < 0.0:
			n = -n
		for o in 3:
			normals[indices[t + o]] += n
	for i in normals.size():
		normals[i] = normals[i].normalized() if normals[i].length() > 0.0 else Vector3.UP
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = verts
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_TEX_UV] = uvs
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh


## Fafajta: {"meshes": [törzs, lomb], "mats": [törzs, lomb]}. "plain": a textúrás stílus egyszerű fája;
## "deciduous" / "autumn": rögös gömbkorona; "conifer": kúp.
static func _species_parts(kind: String) -> Dictionary:
	if _species.has(kind):
		return _species[kind]
	var trunk := CylinderMesh.new()
	trunk.radial_segments = 6
	trunk.rings = 1
	trunk.top_radius = 0.045
	trunk.bottom_radius = 0.06
	trunk.height = 0.4
	var canopy: PrimitiveMesh
	var lift := 0.62
	var lumpy := 0.0
	var shade := 1.0
	if kind == "conifer":
		trunk.top_radius = 0.03
		trunk.bottom_radius = 0.05
		trunk.height = 0.3
		var cone := CylinderMesh.new()
		cone.top_radius = 0.0
		cone.bottom_radius = 0.3
		cone.height = 0.9
		cone.radial_segments = 8
		cone.rings = 3
		canopy = cone
		lift = 0.65
		shade = 0.6
	else:
		var sphere := SphereMesh.new()
		sphere.radius = 0.34
		sphere.height = 0.72
		sphere.radial_segments = 8 if kind == "plain" else 14
		sphere.rings = 5 if kind == "plain" else 9
		canopy = sphere
		if kind != "plain":
			lumpy = 0.16
			shade = 0.55
	var mats := []
	for i in 2:
		var m := ShaderMaterial.new()
		m.shader = TREE_SHADER
		mats.append(m)
	mats[0].set_shader_parameter("sway", 0.008)
	mats[1].set_shader_parameter("lumpy", lumpy)
	mats[1].set_shader_parameter("shade_low", shade)
	_species[kind] = {"meshes": [_shifted(trunk, trunk.height / 2.0), _shifted(canopy, lift)], "mats": mats}
	return _species[kind]


## A lap oldalfala a külső élek mentén (makettlap-hatás); a szomszéd lap takarja, a lap teteje nem változik.
static func _add_skirt(root: Node3D, geo: Geo, depth: float) -> void:
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for e in geo.outer:
		var a: Vector2 = e[0]
		var b: Vector2 = e[1]
		var d := (b - a).normalized()
		var n := Vector3(d.y, 0.0, d.x)
		var top_a := Vector3(a.x, 0.0, -a.y)
		var top_b := Vector3(b.x, 0.0, -b.y)
		var down := Vector3(0.0, -depth, 0.0)
		for v in [top_a, top_b, top_b + down, top_a, top_b + down, top_a + down]:
			st.set_normal(n)
			st.add_vertex(v)
	var skirt := MeshInstance3D.new()
	skirt.name = "Skirt"
	skirt.mesh = st.commit()
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.30, 0.24, 0.17)
	mat.roughness = 1.0
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	skirt.material_override = mat
	root.add_child(skirt)


## A primitív mesh eltolva, hogy a fa talppontja y = 0 legyen (a ringás onnan nő).
static func _shifted(prim: PrimitiveMesh, dy: float) -> ArrayMesh:
	var arrays := prim.get_mesh_arrays()
	var v: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
	for i in v.size():
		v[i].y += dy
	arrays[Mesh.ARRAY_VERTEX] = v
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	return mesh


## Determinisztikus faültetés a lombmaszkra (a kód a véletlenmag), a figurahelyektől távol.
static func _add_trees(root: Node3D, geo: Geo, code: String, opts: Dictionary, procedural := false) -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = hash(code)
	var pick := RandomNumberGenerator.new()
	pick.seed = hash(code + "/fajta")
	var conifers := float(opts.get("conifer_ratio", 0.3))
	var spacing := float(opts.get("tree_spacing", 0.3))
	var keepout := float(opts.get("tree_keepout", 0.62))
	var hr: Array = opts.get("tree_height", [0.16, 0.26])
	var limit := int(opts.get("tree_max", 160))
	var thr := float(opts.get("foliage_threshold", 0.5))
	var lo := Vector2(INF, INF)
	var hi := Vector2(-INF, -INF)
	for c in geo.hexes:
		lo = lo.min(c - Vector2(HEX_R, HEX_R))
		hi = hi.max(c + Vector2(HEX_R, HEX_R))
	var spots := []
	# tile.json "tree_spots_px" (tools/tree_spots_from_arrows.py): pontosan ezeken a lapkép-pixeleken áll egy-egy
	# fa; a méret a festett korona átmérője pixelben ("tree_footprint_px").
	var manual = opts.get("tree_spots_px")
	var use_manual: bool = manual is Array and not manual.is_empty() and geo.albedo_img != null and geo.has_uv
	if use_manual:
		var size_px := Vector2(geo.albedo_img.get_size())
		var fp: Array = opts.get("tree_footprint_px", [95, 125])
		for m in manual:
			var px := Vector2(float(m[0]), float(m[1]))
			var p := geo.local_of_px(px, size_px)
			var r := rng.randf_range(float(fp[0]), float(fp[1]))
			var size := geo.local_of_px(px + Vector2(r, 0.0), size_px).distance_to(p) \
					/ float(opts.get("impostor_footprint", 1.0))
			spots.append([p, size, rng.randf() * TAU, rng.randf(), geo.uv_of(p)])
	var y := lo.y
	while y <= hi.y and not use_manual:
		var x := lo.x
		while x <= hi.x:
			var p := Vector2(x + rng.randf_range(-0.4, 0.4) * spacing, y + rng.randf_range(-0.4, 0.4) * spacing)
			var size := rng.randf_range(float(hr[0]), float(hr[1]))
			var turn := rng.randf() * TAU
			var phase := rng.randf()
			x += spacing
			if geo.nearest_pad(p) < keepout or geo.nearest_centre(p) > 0.86 or geo.edge_distance(p) < 0.12:
				continue
			var uv := geo.uv_of(p)
			var leaf := 0.0
			var need := thr
			if geo.tree_img != null:
				leaf = Geo.sample(geo.tree_img, uv, 0)
				need = 0.5
			else:
				leaf = Geo.sample(geo.mask_img, uv, 1)
				if geo.foliage_extra != null:
					leaf = maxf(leaf, Geo.sample(geo.foliage_extra, uv, 1))
			if leaf < need or Geo.sample(geo.mask_img, uv, 0) > 0.2:
				continue
			spots.append([p, size, turn, phase, uv])
		y += spacing * 0.866
	if spots.size() > limit:
		spots.resize(limit)
	if spots.is_empty():
		return
	# A fafajtát és a lomb színét a lapkép színe adja az adott ponton (piros/narancs = őszi).
	var groups := {}
	for s in spots:
		var c := Color(Geo.sample(geo.albedo_img, s[4], 0), Geo.sample(geo.albedo_img, s[4], 1),
				Geo.sample(geo.albedo_img, s[4], 2))
		var kind := "plain"
		var col := c * 0.85
		if procedural:
			var jitter := pick.randf_range(0.85, 1.15)
			if c.r > c.g * 1.45 and c.r > c.b * 1.6 and c.r > 0.3:
				kind = "autumn"
				col = Color(minf(c.r * 1.25, 1.0), c.g * 0.9, c.b * 0.8) * jitter
			elif (geo.tree_img != null and (Geo.sample(geo.tree_img, s[4], 1) > 0.5 or c.b > c.r * 1.05)) \
					or (geo.tree_img == null and pick.randf() < conifers):
				kind = "conifer"
				col = Color(0.14, 0.26, 0.14) * jitter
			else:
				kind = "deciduous"
				col = c.lerp(Color(0.21, 0.33, 0.09), 0.5) * jitter
		if not groups.has(kind):
			groups[kind] = []
		groups[kind].append([s, col])
	if bool(opts.get("_hybrid", false)):
		var imp := []
		for kind in groups:
			var names: Array = IMPOSTOR_SETS[kind]
			if names.is_empty():
				continue
			for item in groups[kind]:
				var s = item[0]
				var c := Color(Geo.sample(geo.albedo_img, s[4], 0), Geo.sample(geo.albedo_img, s[4], 1),
						Geo.sample(geo.albedo_img, s[4], 2))
				var avg := _area_colour(geo, s[4], 0.012)
				var col := avg
				if kind != "autumn":
					col = avg.lerp(LEAF_GREEN * (avg.get_luminance() / LEAF_GREEN.get_luminance()), 0.35)
				col = col * float(opts.get("impostor_brightness", 0.8)) * pick.randf_range(0.88, 1.12)
				imp.append({"model": names[pick.randi() % names.size()], "p": s[0],
						"footprint": s[1] * float(opts.get("impostor_footprint", 1.0)), "turn": s[2],
						"color": col.srgb_to_linear()})
		if _add_impostors(root, imp, geo, opts.get("_project_dir", "")):
			return
	if procedural and bool(opts.get("models", true)):
		var placed := []
		for kind in groups:
			var names: Array = MODEL_SETS[kind]
			for item in groups[kind]:
				var s = item[0]
				placed.append({"model": names[pick.randi() % names.size()], "p": s[0], "height": s[1],
						"turn": s[2], "color": item[1]})
		if _add_models(root, placed, geo, opts.get("_project_dir", ""), "tree", "Canopies_"):
			return
	for kind in groups:
		var parts := _species_parts(kind)
		var items: Array = groups[kind]
		for part in 2:
			var mm := MultiMesh.new()
			mm.transform_format = MultiMesh.TRANSFORM_3D
			mm.use_colors = true
			mm.use_custom_data = true
			mm.mesh = parts.meshes[part]
			mm.instance_count = items.size()
			for i in items.size():
				var s = items[i][0]
				var p: Vector2 = s[0]
				var basis := Basis(Vector3.UP, s[2]).scaled(Vector3(s[1], s[1], s[1]))
				mm.set_instance_transform(i, Transform3D(basis, Vector3(p.x, geo.height(p), -p.y)))
				var col: Color = Color(0.30, 0.22, 0.14) if part == 0 else items[i][1]
				mm.set_instance_color(i, col.srgb_to_linear())
				mm.set_instance_custom_data(i, Color(s[3], 0, 0, 0))
			var inst := MultiMeshInstance3D.new()
			inst.name = ("Trunks_" if part == 0 else "Canopies_") + kind
			inst.multimesh = mm
			inst.material_override = parts.mats[part]
			root.add_child(inst)


## Kenney GLB modell futás közbeni betöltése (GLTFDocument), felületei anyagnév szerint összevonva.
## -> {"mesh": ArrayMesh, "height": float, "width": float}, vagy {} ha nincs meg a fájl.
## role: "tree" / "bush" (szél), "rock" (példányszín), "prop" (álló, az eredeti színek tompítva).
static func _model(project_dir: String, model_name: String, role: String) -> Dictionary:
	var key := model_name + "/" + role
	if _models.has(key):
		return _models[key]
	var path := project_dir.path_join(MODEL_DIR).path_join(model_name + ".glb")
	if role == "pbr":
		path = project_dir.path_join("thirdparty/polyhaven").path_join(model_name).path_join(model_name + "_1k.gltf")
	var out := {}
	if FileAccess.file_exists(path):
		var doc := GLTFDocument.new()
		var state := GLTFState.new()
		state.base_path = path.get_base_dir()
		if doc.append_from_file(path, state) == OK:
			var scene := doc.generate_scene(state)
			if scene != null:
				var parts := []
				_collect_meshes(scene, Transform3D.IDENTITY, parts)
				scene.free()
				out = _bake_model(parts, role)
				var wind := texture_of(project_dir.path_join("thirdparty/simplegrass/wind_pattern.png"))
				if not out.is_empty():
					for s in (out.mesh as ArrayMesh).get_surface_count():
						var sm := (out.mesh as ArrayMesh).surface_get_material(s) as ShaderMaterial
						if sm != null:
							sm.set_shader_parameter("wind_pattern", wind)
	_models[key] = out
	return out


static func _collect_meshes(node: Node, xform: Transform3D, parts: Array) -> void:
	var t := xform
	if node is Node3D:
		t = xform * (node as Node3D).transform
	var mesh: Mesh = null
	if node is MeshInstance3D:
		mesh = (node as MeshInstance3D).mesh
	elif node is ImporterMeshInstance3D and (node as ImporterMeshInstance3D).mesh != null:
		mesh = (node as ImporterMeshInstance3D).mesh.get_mesh()
	if mesh != null:
		for s in mesh.get_surface_count():
			parts.append([mesh, s, t, mesh.surface_get_material(s)])
	for c in node.get_children():
		_collect_meshes(c, t, parts)


static func _bake_model(parts: Array, role: String) -> Dictionary:
	var box := AABB()
	var first := true
	for part in parts:
		var a: PackedVector3Array = (part[0] as Mesh).surface_get_arrays(part[1])[Mesh.ARRAY_VERTEX]
		for v in a:
			var w: Vector3 = part[2] * v
			if first:
				box = AABB(w, Vector3.ZERO)
				first = false
			else:
				box = box.expand(w)
	if first or box.size.y <= 0.0:
		return {}
	var lift := Transform3D(Basis.IDENTITY, Vector3(-box.get_center().x, -box.position.y, -box.get_center().z))
	var by_mat := {}
	for part in parts:
		var m: Material = part[3]
		var mname := m.resource_name if m != null else ""
		if not by_mat.has(mname):
			var st := SurfaceTool.new()
			by_mat[mname] = [st, m]
		(by_mat[mname][0] as SurfaceTool).append_from(part[0], part[1], lift * part[2])
	var mesh := ArrayMesh.new()
	for mname in by_mat:
		var st: SurfaceTool = by_mat[mname][0]
		st.commit(mesh)
		mesh.surface_set_material(mesh.get_surface_count() - 1, _model_material(mname, by_mat[mname][1], role,
				box.size.y))
	return {"mesh": mesh, "height": box.size.y, "width": maxf(box.size.x, box.size.z)}


static func _model_material(mname: String, src: Material, role: String, height: float) -> Material:
	if role == "pbr":
		return src
	var orig := Color(0.5, 0.5, 0.5)
	if src is BaseMaterial3D:
		orig = (src as BaseMaterial3D).albedo_color
	var lname := mname.to_lower()
	var m := ShaderMaterial.new()
	m.shader = WIND_SHADER
	m.set_shader_parameter("model_height", height)
	var windy := role == "tree" or role == "bush"
	if lname.contains("leaf") or (windy and (lname == "_defaultmat" or lname.contains("grass"))):
		m.set_shader_parameter("instance_tint", true)
		m.set_shader_parameter("leaf", 1.0)
		m.set_shader_parameter("shade_low", 0.62)
	elif lname.contains("wood"):
		m.set_shader_parameter("surface_color", BIRCH if lname.contains("birch") else BARK)
	elif lname.contains("grass") and role != "prop":
		m.set_shader_parameter("surface_color", MOSS)
	elif role == "rock":
		m.set_shader_parameter("instance_tint", true)
		m.set_shader_parameter("shade_low", 0.8)
	else:
		var grey := orig.get_luminance()
		m.set_shader_parameter("surface_color", orig.lerp(Color(grey, grey * 0.97, grey * 0.9), 0.65) * 0.9)
	if windy:
		m.set_shader_parameter("bend", 0.02 if role == "tree" else 0.006)
		m.set_shader_parameter("flutter", 0.02 if role == "tree" else 0.012)
	return m


## placed: [{"model", "p" (lap-lokális), "height" (világ), "turn", "color"}]; modellenként egy MultiMesh.
## false, ha egyik modell sincs meg (a hívó ilyenkor a régi primitív fákra vált).
static func _add_models(root: Node3D, placed: Array, geo: Geo, project_dir: String, role: String,
		prefix: String) -> bool:
	var by_model := {}
	for it in placed:
		if not by_model.has(it.model):
			by_model[it.model] = []
		by_model[it.model].append(it)
	var any := false
	for model_name in by_model:
		var model := _model(project_dir, model_name, role)
		if model.is_empty():
			continue
		any = true
		var items: Array = by_model[model_name]
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.use_colors = true
		mm.mesh = model.mesh
		mm.instance_count = items.size()
		for i in items.size():
			var it: Dictionary = items[i]
			var k: float = float(it.height) / float(model.width if it.get("fit", "") == "width" else model.height)
			var p: Vector2 = it.p
			var basis := Basis(Vector3.UP, float(it.turn)).scaled(Vector3(k, k, k))
			var y := geo.height(p) - (0.01 if role == "rock" or role == "pbr" else 0.0)
			mm.set_instance_transform(i, Transform3D(basis, Vector3(p.x, y, -p.y)))
			mm.set_instance_color(i, (it.color as Color).srgb_to_linear())
		var inst := MultiMeshInstance3D.new()
		inst.name = prefix + str(model_name)
		inst.multimesh = mm
		root.add_child(inst)
	return any


## A lapkép színének árnyalata 1 körüli szorzóként (a világosságot nem viszi át).
static func _hue_of(c: Color) -> Color:
	var l := maxf((c.r + c.g + c.b) / 3.0, 0.05)
	return Color(clampf(c.r / l, 0.6, 1.4), clampf(c.g / l, 0.6, 1.4), clampf(c.b / l, 0.6, 1.4))


## A lapkép átlagszíne egy kis körben (UV-sugár), hogy ne a lomb egy sötét rése vagy törzse adja a színt.
static func _area_colour(geo: Geo, uv: Vector2, r: float) -> Color:
	var acc := Color(0, 0, 0)
	for k in 9:
		var o := Vector2.ZERO if k == 0 else Vector2.from_angle(TAU * k / 8.0) * r
		var q := uv + o
		acc += Color(Geo.sample(geo.albedo_img, q, 0), Geo.sample(geo.albedo_img, q, 1), Geo.sample(geo.albedo_img, q, 2))
	return acc / 9.0


## A sütött lomb átlagos lineáris világossága (a fedett képpontokon, ritkított mintavétellel).
static func _mean_lum(img: Image) -> float:
	var s := 0.0
	var n := 0
	for y in range(0, img.get_height(), 4):
		for x in range(0, img.get_width(), 4):
			var c := img.get_pixel(x, y)
			if c.a > 0.5:
				var l := c.srgb_to_linear()
				s += l.r * 0.3 + l.g * 0.59 + l.b * 0.11
				n += 1
	return s / n if n > 0 else 0.3


## Fa-impostorok (impostors/<név>_albedo.png, _normal.png, .json; tools/bake_impostors.gd).
## placed: [{"model", "p", "footprint" (a kép oldala világegységben, kb. a koronaátmérő), "turn", "color" (szorzó)}];
## false, ha egy impostor sincs meg.
static func _add_impostors(root: Node3D, placed: Array, geo: Geo, project_dir: String) -> bool:
	var by_model := {}
	for it in placed:
		if not by_model.has(it.model):
			by_model[it.model] = []
		by_model[it.model].append(it)
	var any := false
	var wind := texture_of(project_dir.path_join("thirdparty/simplegrass/wind_pattern.png"))
	for model_name in by_model:
		var base := project_dir.path_join("impostors").path_join(str(model_name))
		if not FileAccess.file_exists(base + ".json"):
			continue
		var meta = JSON.parse_string(FileAccess.get_file_as_string(base + ".json"))
		var albedo := texture_of(base + "_albedo.png")
		var normal := texture_of(base + "_normal.png")
		if not (meta is Dictionary) or albedo == null or normal == null:
			continue
		any = true
		var mat := ShaderMaterial.new()
		mat.shader = IMPOSTOR_SHADER
		mat.set_shader_parameter("albedo_atlas", albedo)
		mat.set_shader_parameter("normal_atlas", normal)
		mat.set_shader_parameter("wind_pattern", wind)
		mat.set_shader_parameter("frames", int(meta.frames))
		mat.set_shader_parameter("grid", int(meta.grid))
		mat.set_shader_parameter("frame_size", float(meta.frame_size))
		mat.set_shader_parameter("centre", Vector3(float(meta.centre[0]), float(meta.centre[1]), float(meta.centre[2])))
		mat.set_shader_parameter("paint_match", true)
		mat.set_shader_parameter("mean_lum", _mean_lum(load_image(base + "_albedo.png")))
		var quad := QuadMesh.new()
		quad.size = Vector2.ONE
		var items: Array = by_model[model_name]
		var mm := MultiMesh.new()
		mm.transform_format = MultiMesh.TRANSFORM_3D
		mm.use_colors = true
		mm.mesh = quad
		mm.instance_count = items.size()
		for i in items.size():
			var it: Dictionary = items[i]
			var p: Vector2 = it.p
			var k := float(it.footprint) / float(meta.frame_size)
			mm.set_instance_transform(i, Transform3D(Basis(Vector3.UP, float(it.turn)).scaled(Vector3(k, k, k)),
					Vector3(p.x, geo.height(p), -p.y)))
			mm.set_instance_color(i, it.color as Color)
		var inst := MultiMeshInstance3D.new()
		inst.name = "Canopies_" + str(model_name)
		inst.multimesh = mm
		inst.material_override = mat
		inst.custom_aabb = AABB(Vector3(-50, -5, -50), Vector3(100, 10, 100))
		root.add_child(inst)
	return any


## Lap-lokális rácspontok a lapon belül, kis véletlen eltolással (a kód + só a véletlenmag).
static func _scatter(geo: Geo, code: String, salt: String, spacing: float, margin: float) -> Array:
	var rng := RandomNumberGenerator.new()
	rng.seed = hash(code + salt)
	var lo := Vector2(INF, INF)
	var hi := Vector2(-INF, -INF)
	for c in geo.hexes:
		lo = lo.min(c - Vector2(HEX_R, HEX_R))
		hi = hi.max(c + Vector2(HEX_R, HEX_R))
	var out := []
	var y := lo.y
	while y <= hi.y:
		var x := lo.x
		while x <= hi.x:
			var p := Vector2(x + rng.randf_range(-0.45, 0.45) * spacing, y + rng.randf_range(-0.45, 0.45) * spacing)
			x += spacing
			if geo.nearest_centre(p) > 0.86 or geo.edge_distance(p) < margin:
				continue
			out.append([p, rng.randf(), rng.randf(), rng.randf()])
		y += spacing * 0.866
	return out


## Sziklák az anyagtérkép szikla-csatornáján (B), a figurahelyektől és a víztől távol.
static func _add_rocks(root: Node3D, geo: Geo, code: String, opts: Dictionary) -> void:
	var keepout := float(opts.get("rock_keepout", 0.3))
	var hr: Array = opts.get("rock_size", [0.035, 0.08])
	var pbr := bool(opts.get("_hybrid", false))
	var placed := []
	for s in _scatter(geo, code, "/szikla", float(opts.get("rock_spacing", 0.1)), 0.1):
		var p: Vector2 = s[0]
		var uv := geo.uv_of(p)
		var rock := Geo.sample(geo.mat_img, uv, 2)
		if rock < 0.45 or Geo.sample(geo.mask_img, uv, 0) > 0.1 or geo.nearest_pad(p) < keepout:
			continue
		if s[1] > 0.35 + 0.5 * rock:
			continue
		var large: bool = rock > 0.75 and s[2] < 0.3
		var names: Array = MODEL_SETS["rock_large" if large else "rock_small"]
		var c := Color(Geo.sample(geo.albedo_img, uv, 0), Geo.sample(geo.albedo_img, uv, 1),
				Geo.sample(geo.albedo_img, uv, 2))
		var grey := c.get_luminance()
		var size := lerpf(float(hr[0]), float(hr[1]), s[3]) * (1.8 if large else 1.0)
		var item := {"model": names[int(s[3] * 97.0) % names.size()], "p": p, "height": size,
				"turn": s[2] * TAU * 3.0, "color": c.lerp(Color(grey, grey, grey * 0.95), 0.6).lerp(Color(0.42, 0.4, 0.37), 0.5) * 0.85}
		if pbr:
			item.model = PBR_ROCKS[int(s[3] * 97.0) % PBR_ROCKS.size()]
			item.height = size * 1.6
			item["fit"] = "width"
		placed.append(item)
		if placed.size() >= int(opts.get("rock_max", 250)):
			break
	if not placed.is_empty():
		_add_models(root, placed, geo, opts.get("_project_dir", ""), "pbr" if pbr else "rock", "Rocks_")


## Fűcsomó: 6 kifelé dőlő lap csillagban (felülnézetből is csomónak látszik), y = 0..1.
static func _grass_blades() -> ArrayMesh:
	if _grass_mesh != null:
		return _grass_mesh
	var st := SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for k in 6:
		var a := PI / 3.0 * k + 0.3 * (k % 2)
		var out := Vector3(cos(a), 0.0, sin(a))
		var side := Vector3(-out.z, 0.0, out.x) * 0.28
		var top := out * 0.55 + Vector3.UP * (0.8 + 0.2 * (k % 2))
		var quad := [[-side, Vector2(0, 1)], [side, Vector2(1, 1)], [side + top, Vector2(1, 0)],
				[-side, Vector2(0, 1)], [side + top, Vector2(1, 0)], [-side + top, Vector2(0, 0)]]
		for q in quad:
			st.set_normal(Vector3.UP)
			st.set_uv(q[1])
			st.add_vertex(q[0])
	_grass_mesh = st.commit()
	return _grass_mesh


## Fű a rét/fű anyagon (R), ösvényen, sziklán, vízen és lomb alatt nem; szín a lapképből.
static func _add_grass(root: Node3D, geo: Geo, code: String, opts: Dictionary) -> void:
	var tex := texture_of(str(opts.get("_project_dir", "")).path_join("thirdparty/simplegrass/grassbushcc008.png"))
	if tex == null:
		return
	var hr: Array = opts.get("grass_height", [0.06, 0.1])
	var thr := float(opts.get("foliage_threshold", 0.5))
	var limit := int(opts.get("grass_max", 12000))
	var items := []
	for s in _scatter(geo, code, "/fu", float(opts.get("grass_spacing", 0.04)), 0.03):
		var p: Vector2 = s[0]
		var uv := geo.uv_of(p)
		var grass := Geo.sample(geo.mat_img, uv, 0)
		if grass < 0.3 or s[1] > 0.4 + grass * 0.6:
			continue
		if Geo.sample(geo.mat_img, uv, 3) > 0.3 or Geo.sample(geo.mat_img, uv, 2) > 0.3:
			continue
		if Geo.sample(geo.mask_img, uv, 0) > 0.08 or Geo.sample(geo.mask_img, uv, 1) > thr:
			continue
		var c := Color(Geo.sample(geo.albedo_img, uv, 0), Geo.sample(geo.albedo_img, uv, 1),
				Geo.sample(geo.albedo_img, uv, 2))
		items.append([p, lerpf(float(hr[0]), float(hr[1]), s[2]), s[3] * TAU,
				c.lerp(Color(0.46, 0.58, 0.2), 0.45) * (0.9 + 0.25 * s[2])])
		if items.size() >= limit:
			break
	if items.is_empty():
		return
	var mm := MultiMesh.new()
	mm.transform_format = MultiMesh.TRANSFORM_3D
	mm.use_colors = true
	mm.mesh = _grass_blades()
	mm.instance_count = items.size()
	for i in items.size():
		var it: Array = items[i]
		var p: Vector2 = it[0]
		var basis := Basis(Vector3.UP, it[2]).scaled(Vector3(it[1] * 1.3, it[1], it[1] * 1.3))
		mm.set_instance_transform(i, Transform3D(basis, Vector3(p.x, geo.height(p) - 0.003, -p.y)))
		mm.set_instance_color(i, (it[3] as Color).srgb_to_linear())
	var inst := MultiMeshInstance3D.new()
	inst.name = "Grass"
	inst.multimesh = mm
	inst.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var mat := ShaderMaterial.new()
	mat.shader = GRASS_SHADER
	mat.set_shader_parameter("texture_albedo", tex)
	mat.set_shader_parameter("wind_pattern", texture_of(str(opts.get("_project_dir", "")).path_join(
			"thirdparty/simplegrass/wind_pattern.png")))
	inst.material_override = mat
	root.add_child(inst)


## tile.json "props": [{"model", "px": [x, y], "angle_deg", "length_px", "lift"}]: álló modellek (pl. hidak)
## a lapkép pixelkoordinátáin; angle_deg a modell X tengelyének iránya a képen (0 = jobbra, óramutató szerint).
static func _add_props(root: Node3D, geo: Geo, props: Array, project_dir: String, size: Vector2,
		warnings: PackedStringArray, code: String) -> void:
	for pr in props:
		if not (pr is Dictionary) or not pr.has("model") or not pr.has("px"):
			warnings.append("%s: hibás props elem" % code)
			continue
		var model := _model(project_dir, str(pr.model), "prop")
		if model.is_empty():
			warnings.append("%s: nincs meg a modell: %s" % [code, pr.model])
			continue
		var px := Vector2(float(pr.px[0]), float(pr.px[1]))
		var a := deg_to_rad(float(pr.get("angle_deg", 0.0)))
		var length := float(pr.get("length_px", 60.0))
		var p0 := geo.local_of_px(px, size)
		var p1 := geo.local_of_px(px + Vector2(cos(a), sin(a)) * length, size)
		var d := p1 - p0
		var k := d.length() / float(model.width)
		var inst := MeshInstance3D.new()
		inst.name = "Prop_" + str(pr.model)
		inst.mesh = model.mesh
		inst.transform = Transform3D(Basis(Vector3.UP, atan2(d.y, d.x)).scaled(Vector3(k, k * float(pr.get(
				"height_scale", 1.0)), k)), Vector3(p0.x, float(pr.get("lift", 0.0)), -p0.y))
		root.add_child(inst)


## Nincs kép: színes hatszögek és a lapkód, hogy az elem ne tűnjön el.
static func _add_hex_fallback(root: Node3D, geo: Geo, code: String) -> void:
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color(0.36, 0.45, 0.25)
	for c in geo.hexes:
		var hex := MeshInstance3D.new()
		var cyl := CylinderMesh.new()
		cyl.top_radius = HEX_R * 0.97
		cyl.bottom_radius = HEX_R * 0.97
		cyl.height = 0.02
		cyl.radial_segments = 6
		hex.mesh = cyl
		hex.material_override = mat
		hex.position = Vector3(c.x, -0.01, -c.y)
		hex.rotation.y = deg_to_rad(30.0)
		root.add_child(hex)
	var label := Label3D.new()
	label.text = code
	label.pixel_size = 0.01
	label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	label.no_depth_test = true
	label.position = Vector3(geo.hexes[0].x if geo.hexes.size() else 0.0, 0.02, -(geo.hexes[0].y if geo.hexes.size() else 0.0))
	root.add_child(label)
