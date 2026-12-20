class_name BattleBuilder
extends RefCounted
## Csatatér (Battleboard kalandok) a játék saját 3D assetjeiből: data/3d/battle (tools/export_battle_3d.py).
##
## Az elrendezés "battle" része: {"scene": "forest"|"rock"|"town", "boards": [{index, x, y, skin, visible}],
## "terrain": [{id, kind, name, x, y, rotation_deg, visible}]}. A táblajelenetek világkoordinátásak (a csomópont
## az origóban); a tereptárgy (x, 0, -y) helyen áll, rotation.y = rotation_deg.

## A tábla kerete a skinjét követi, nem a jelenetet (Bandit Fort: erdei jelenet, a Quarry tábla körül sziklák).
const SKIN_SCENES := {"Grass": "forest", "Quarry": "rock", "Town": "town"}

const TOKEN_THICKNESS := 0.07

var data_dir := ""
var battle_dir := ""
var index := {}
var root: Node3D
var scene_name := ""
var boards := {}      # board index -> {"node", "skin"}
var terrain := {}     # id -> {"sig", "node"}
var tokens := {}      # id -> {"sig", "node"}
var fire_lights := []
var warnings := PackedStringArray()

static var _scenes := {}
static var _face_shader: Shader
static var _map_face_shader: Shader


func _init(data: String, parent: Node3D) -> void:
	data_dir = data
	battle_dir = data_dir.path_join("3d/battle")
	var raw = JSON.parse_string(FileAccess.get_file_as_string(battle_dir.path_join("index.json"))) \
		if FileAccess.file_exists(battle_dir.path_join("index.json")) else null
	index = raw if typeof(raw) == TYPE_DICTIONARY else {}
	root = Node3D.new()
	root.name = "Battle"
	parent.add_child(root)


func active() -> bool:
	return not boards.is_empty()


## battle: az elrendezés "battle" része, vagy null (nincs csata: minden eltűnik).
func sync(battle) -> void:
	warnings = PackedStringArray()
	if typeof(battle) != TYPE_DICTIONARY:
		clear()
		return
	if index.is_empty():
		warnings.append("nincs csatatér-export: futtasd a tools/export_battle_3d.py-t")
	var want_scene := str(battle.get("scene", "forest"))
	if want_scene != scene_name:
		clear()
		scene_name = want_scene
	var seen := {}
	for b in battle.get("boards", []):
		var i := int(b.get("index", 0))
		seen[i] = true
		_board(i, str(b.get("skin", "")), bool(b.get("visible", true)))
	for i in boards.keys():
		if not seen.has(i):
			boards[i].node.queue_free()
			boards.erase(i)
	var tseen := {}
	for t in battle.get("terrain", []):
		tseen[t.id] = true
		_terrain(t)
	for id in terrain.keys():
		if not tseen.has(id):
			terrain[id].node.queue_free()
			terrain.erase(id)
	var kseen := {}
	for t in battle.get("tokens", []):
		kseen[t.id] = true
		_token(t)
	for id in tokens.keys():
		if not kseen.has(id):
			tokens[id].node.queue_free()
			tokens.erase(id)


func clear() -> void:
	for group in [boards, terrain, tokens]:
		for item in group.values():
			item.node.queue_free()
		group.clear()
	scene_name = ""


## Zseton (ellenség, keresés, ...): {id, kind, x, y, art, face_v, square, size, rotation_deg, color, visible};
## vékony korong sötét peremmel, tetején a játék zsetonképének arca (a kép felső face_v része).
func _token(t: Dictionary) -> void:
	var sig := JSON.stringify([t.kind, t.x, t.y, t.get("art"), t.size, t.rotation_deg])
	var cur = tokens.get(t.id)
	if cur != null and cur.sig == sig:
		cur.node.visible = bool(t.get("visible", true))
		return
	if cur != null:
		cur.node.queue_free()
	var node := make_token(t, data_dir)
	root.add_child(node)
	tokens[t.id] = {"sig": sig, "node": node}


## A lapkatérképen a jelző arca a domborzat és a tereptárgyak fölé rajzolódik.
static func make_token(t: Dictionary, data: String, on_map := false) -> Node3D:
	var size := float(t.size)
	var square := bool(t.get("square", false))
	var node := Node3D.new()
	node.name = "Tok_%s" % str(t.id)
	if not on_map:
		var body := MeshInstance3D.new()
		var rim := StandardMaterial3D.new()
		rim.albedo_color = Color8(34, 30, 26)
		rim.roughness = 0.7
		if square:
			var box := BoxMesh.new()
			box.size = Vector3(size * 0.97, TOKEN_THICKNESS, size * 0.97)
			box.material = rim
			body.mesh = box
		else:
			var disc := CylinderMesh.new()
			disc.top_radius = size / 2.0
			disc.bottom_radius = size / 2.0
			disc.height = TOKEN_THICKNESS
			disc.radial_segments = 48
			disc.material = rim
			body.mesh = disc
		body.position.y = TOKEN_THICKNESS / 2.0
		node.add_child(body)
	var face := MeshInstance3D.new()
	var quad := QuadMesh.new()
	quad.size = Vector2(size, size)
	quad.orientation = PlaneMesh.FACE_Y
	var mat := ShaderMaterial.new()
	mat.shader = _token_shader(on_map)
	if on_map:
		mat.render_priority = 10
	var art := str(t.get("art", "")) if t.get("art") != null else ""
	var tex := TileBuilder.texture_of(data.path_join(art)) if art != "" else null
	mat.set_shader_parameter("has_face", tex != null)
	if tex != null:
		mat.set_shader_parameter("face", tex)
	mat.set_shader_parameter("face_v", float(t.get("face_v", 1.0)))
	mat.set_shader_parameter("square", square)
	mat.set_shader_parameter("tint", Color(str(t.get("color", "#cccccc"))))
	quad.material = mat
	face.mesh = quad
	face.position.y = 0.002 if on_map else TOKEN_THICKNESS + 0.002
	face.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	node.add_child(face)
	node.position = Vector3(float(t.x), 0.0, -float(t.y))
	node.rotation.y = deg_to_rad(float(t.rotation_deg))
	node.visible = bool(t.get("visible", true))
	return node


static func _token_shader(on_map: bool) -> Shader:
	if _face_shader == null:
		_face_shader = Shader.new()
		_face_shader.code = """
shader_type spatial;
uniform sampler2D face : source_color, filter_linear_mipmap;
uniform bool has_face = true;
uniform float face_v = 1.0;
uniform bool square = false;
uniform vec4 tint : source_color = vec4(0.8);
void fragment() {
	vec2 p = UV - 0.5;
	// a kerek arc a kép szélén túlfut (a játékban a perem takarja): 2,5 %-kal beljebb vágva, sötét peremmel
	float edge = square ? length(max(abs(p) - 0.38, 0.0)) - 0.12 + 0.015 : length(p) - 0.475;
	if (edge > 0.0) discard;
	vec3 c = has_face ? texture(face, vec2(UV.x, UV.y * face_v)).rgb : tint.rgb;
	ALBEDO = mix(c, vec3(0.13, 0.12, 0.1), smoothstep(-0.035, -0.02, edge));
	ROUGHNESS = 0.75;
}
"""
	if on_map:
		if _map_face_shader == null:
			_map_face_shader = Shader.new()
			_map_face_shader.code = _face_shader.code.replace(
				"shader_type spatial;", "shader_type spatial;\nrender_mode unshaded, depth_test_disabled, depth_draw_never;") \
				.replace("ROUGHNESS = 0.75;", "ALPHA = 1.0;")
		return _map_face_shader
	return _face_shader


## A látható táblák sarkai világkoordinátában (kameraillesztéshez).
func visible_points() -> Array:
	var pts := []
	var half := float(index.get("board_size", 10.0)) / 2.0
	var centres: Array = index.get("board_centres", [[0.0, 0.0], [10.0, 0.0]])
	for i in boards:
		if not boards[i].node.visible or i >= centres.size():
			continue
		var c: Array = centres[i]
		for dx in [-half, half]:
			for dy in [-half, half]:
				pts.append(Vector3(float(c[0]) + dx, 0.0, -(float(c[1]) + dy)))
	return pts


func _board(i: int, skin: String, visible: bool) -> void:
	var b = boards.get(i)
	if b != null and b.skin == skin:
		b.node.visible = visible
		return
	if b != null:
		b.node.queue_free()
	var entry: Dictionary = index.get("scenes", {}).get(SKIN_SCENES.get(skin, scene_name), {}) \
		.get("board%d" % (i + 1), {})
	var node := _instance(str(entry.get("file", "")))
	if node == null:
		warnings.append("hiányzó táblajelenet: %s board%d" % [SKIN_SCENES.get(skin, scene_name), i + 1])
		node = Node3D.new()
	node.name = "Board%d" % (i + 1)
	var skin_file := str(index.get("skins", {}).get(skin, ""))
	if skin_file != "":
		var tex := TileBuilder.texture_of(battle_dir.path_join(skin_file))
		if tex != null:
			_apply_skin(node, tex)
	node.visible = visible
	root.add_child(node)
	boards[i] = {"node": node, "skin": skin}


static func _apply_skin(node: Node, tex: Texture2D) -> void:
	if node is MeshInstance3D:
		var mesh: Mesh = (node as MeshInstance3D).mesh
		for s in mesh.get_surface_count():
			var mat := mesh.surface_get_material(s) as BaseMaterial3D
			if mat != null and mat.resource_name == "BoardGround":
				var copy := mat.duplicate() as BaseMaterial3D
				copy.albedo_texture = tex
				(node as MeshInstance3D).set_surface_override_material(s, copy)
	for c in node.get_children():
		_apply_skin(c, tex)


func _terrain(t: Dictionary) -> void:
	var sig := JSON.stringify([t.kind, t.x, t.y, t.rotation_deg])
	var cur = terrain.get(t.id)
	if cur != null and cur.sig == sig:
		cur.node.visible = bool(t.get("visible", true))
		return
	if cur != null:
		cur.node.queue_free()
	var node: Node3D = null
	var entry = index.get("terrain", {}).get(t.kind)
	if entry != null:
		node = _instance(str(entry.get("file", "")))
	if node == null:
		node = _flat_token(index.get("flat", {}).get(t.kind, {}))
	if node == null:
		warnings.append("nincs modell: %s" % t.kind)
		node = Node3D.new()
	decorate(str(t.kind), node)
	node.name = "T_%s" % str(t.id)
	node.position = Vector3(float(t.x), 0.0, -float(t.y))
	node.rotation.y = deg_to_rad(float(t.rotation_deg))
	node.visible = bool(t.get("visible", true))
	root.add_child(node)
	terrain[t.id] = {"sig": sig, "node": node}


## A modellből kimaradt effektek: a tábortűz lángja (a játék Fire01 flipbookja) és pislákoló fénye.
func decorate(kind: String, node: Node3D) -> void:
	if kind != "Terrain_Fire" or not index.has("fire"):
		return
	var fire: Dictionary = index.fire
	var tex := TileBuilder.texture_of(battle_dir.path_join(str(fire.texture)))
	if tex != null:
		var mat := StandardMaterial3D.new()
		mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		mat.blend_mode = BaseMaterial3D.BLEND_MODE_ADD
		mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
		mat.billboard_mode = BaseMaterial3D.BILLBOARD_PARTICLES
		mat.billboard_keep_scale = true
		mat.vertex_color_use_as_albedo = true
		mat.albedo_texture = tex
		mat.particles_anim_h_frames = int(fire.frames[0])
		mat.particles_anim_v_frames = int(fire.frames[1])
		mat.particles_anim_loop = true
		var quad := QuadMesh.new()
		quad.size = Vector2(1.0, 1.0)   # a flipbook-cellában a láng csak a közepe
		quad.material = mat
		var proc := ParticleProcessMaterial.new()
		proc.emission_shape = ParticleProcessMaterial.EMISSION_SHAPE_SPHERE
		proc.emission_sphere_radius = 0.07
		proc.direction = Vector3.UP
		proc.spread = 12.0
		proc.initial_velocity_min = 0.25
		proc.initial_velocity_max = 0.45
		proc.gravity = Vector3(0, 0.2, 0)
		proc.scale_min = 0.7
		proc.scale_max = 1.1
		proc.anim_speed_min = 1.0
		proc.anim_speed_max = 1.4
		proc.anim_offset_max = 1.0
		var ramp := Gradient.new()
		ramp.offsets = PackedFloat32Array([0.0, 0.15, 1.0])
		ramp.colors = PackedColorArray([Color(1, 1, 1, 0), Color(1, 1, 1, 1), Color(1, 0.6, 0.3, 0)])
		var ramp_tex := GradientTexture1D.new()
		ramp_tex.gradient = ramp
		proc.color_ramp = ramp_tex
		var particles := GPUParticles3D.new()
		particles.name = "Flame"
		particles.amount = 24
		particles.lifetime = 0.8
		particles.preprocess = 1.0
		particles.process_material = proc
		particles.draw_pass_1 = quad
		particles.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		particles.position = Vector3(0, 0.12, 0)
		particles.visibility_aabb = AABB(Vector3(-1, -0.5, -1), Vector3(2, 2.5, 2))
		node.add_child(particles)
	var l: Dictionary = fire.light
	var light := OmniLight3D.new()
	light.name = "FireLight"
	light.light_color = Color(float(l.color[0]), float(l.color[1]), float(l.color[2]))
	light.omni_range = float(l.range) * 1.4
	light.light_energy = float(l.intensity) * 0.35
	light.position = Vector3(0, float(l.height), 0)
	light.set_meta("base_energy", light.light_energy)
	node.add_child(light)
	fire_lights.append(light)


## Pislákolás: a main.gd hívja képkockánként.
func tick(t: float) -> void:
	for i in range(fire_lights.size() - 1, -1, -1):
		var light = fire_lights[i]
		if not is_instance_valid(light):
			fire_lights.remove_at(i)
			continue
		var k := 0.85 + 0.1 * sin(t * 13.0 + i) + 0.07 * sin(t * 23.0 + 2.0 * i)
		light.light_energy = float(light.get_meta("base_energy")) * k


## entry: {"file", "width", "height"} – a 2D zseton lapja és mérete a táblán.
func _flat_token(entry: Dictionary) -> Node3D:
	if str(entry.get("file", "")) == "":
		return null
	var tex := TileBuilder.texture_of(battle_dir.path_join(str(entry.file)))
	if tex == null:
		return null
	var quad := QuadMesh.new()
	quad.size = Vector2(float(entry.get("width", 1.0)), float(entry.get("height", 1.0)))
	quad.orientation = PlaneMesh.FACE_Y
	var mat := StandardMaterial3D.new()
	mat.albedo_texture = tex
	mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
	mat.alpha_scissor_threshold = 0.5
	quad.material = mat
	var mi := MeshInstance3D.new()
	mi.mesh = quad
	mi.position.y = 0.02
	mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var holder := Node3D.new()
	holder.add_child(mi)
	return holder


## glTF -> új csomópont; a betöltött jelenetet PackedScene-ként gyorsítótárazza.
func _instance(file: String) -> Node3D:
	if file == "":
		return null
	var path := battle_dir.path_join(file)
	if not _scenes.has(path):
		var packed: PackedScene = null
		if FileAccess.file_exists(path):
			var doc := GLTFDocument.new()
			var state := GLTFState.new()
			if doc.append_from_file(path, state) == OK:
				var scene := doc.generate_scene(state)
				if scene != null:
					packed = PackedScene.new()
					packed.pack(scene)
					scene.free()
		_scenes[path] = packed
	var cached: PackedScene = _scenes[path]
	return cached.instantiate() as Node3D if cached != null else null
