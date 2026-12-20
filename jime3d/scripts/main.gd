extends Node3D
## JiME 3D térkép. Rögzített ortografikus kamera (kalibrációból); a játéknézetben semmi nem mozgatja.
##
## Billentyűk: F11 teljes képernyő · P / Szóköz animáció szünet · F2 kalibráció · F3 3D ↔ 2D lapok ·
## Ctrl+Q kilépés. Csatában: görgő nagyítás, jobb gombos húzás forgatás, középső gomb alaphelyzet. Kalibrációban: nyilak mozgatás, +/- méret, PgUp/PgDn döntés, R 90° forgatás,
## F illesztés a látható lapokra, Enter mentés, Esc elvetés.
## Parancssor (a "--" után): --fullscreen --layout=PATH --calibration=PATH --calibrate --fit-calibration --flat
## --paused --screenshot=PATH [--frames=N] --render-frames=DIR [--render-size=WxH] --follow --quality=fast|balanced|high --show-fps
## --follow (a mesélő térképablakában): a lapkatérkép felülnézetből mindig a kaland összes lapjára illeszkedik, mint a
## 2D térkép (settings.json "map_rotation": "auto" | "0" | "90" | "180" | "270", "battle_zoom" = a térkép nagyítása);
## a kalibráció ilyenkor nem számít. A csata a saját döntött nézetét használja.

const BG := Color("#16150f")
const POLL_S := 0.5

var project_dir := ""
var settings := {}
var data_dir := ""
var layout_path := ""
var calib_path := ""
var calib := {}
var saved_calib := {}

var camera: Camera3D
var sun: DirectionalLight3D
var world_env: Environment
var quality_override := ""
var show_fps := false
var overlay: Control
var tiles_root: Node3D
var map_tokens_root: Node3D
var outline_mesh: MeshInstance3D
var battle: BattleBuilder
var battle_view := {}       # csatában: a látható táblákra illesztett nézet (a kalibráció érintetlen marad)
var battle_sig := ""
var follow := false         # --follow: a lapkatérkép a 2D térképhez hasonlóan mindig az összes lapra illeszkedik
var map_view := {}          # --follow mellett a lapkatérkép felülnézete (a kalibráció érintetlen marad)
var map_rot := 0
var wheel_zoom := 1.0       # egérgörgő csatában, a settings.json "battle_zoom"-ja fölött
var drag_rotation := 0.0    # jobb gombos húzás csatában, a "battle_view_rotation_deg" fölött
var settings_body := ""

var tiles := {}             # id -> {"sig", "node", "mode", "entry", "geo", "pad_heights", "explored"}
var map_tokens := {}        # id -> {"entry", "node"}
var layout_body := ""
var poll_left := 0.0
var errors := PackedStringArray()
var warnings := PackedStringArray()
var alerts := PackedStringArray()
var overflow := PackedStringArray()
var notice := ""
var notice_left := 0.0

var animate := true
var anim_time := 0.0
var calibrating := false
var flat_mode := false

var refit := false
var screenshot_path := ""
var screenshot_frames := 90
var render_dir := ""
var render_size := Vector2i(3840, 2160)
var render_view: SubViewport
var render_cam: Camera3D
var render_frame := 0
var table_rect := Rect2i()       # the table screen's visible part (KERET_TABLE_SCREEN), Godot screen coordinates
var table_full := false          # "full screen" is a borderless window over table_rect
var windowed_rect := Rect2i()    # the window before that


func _ready() -> void:
	project_dir = ProjectSettings.globalize_path("res://")
	settings_body = _file_body(project_dir.path_join("settings.json"))
	var initial = JSON.parse_string(settings_body) if not settings_body.is_empty() else null
	settings = initial if initial is Dictionary else {}
	data_dir = _abs(settings.get("data_dir", "../data"))
	layout_path = _abs(settings.get("layout_file", "../data/3d/layout.json"))
	calib_path = _abs(settings.get("calibration_file", "calibration.json"))
	_load_language(str(settings.get("ui_language", "hu")))
	animate = bool(settings.get("animate", true))
	var fullscreen := bool(settings.get("fullscreen", false))
	for arg in OS.get_cmdline_user_args():
		if arg == "--fullscreen":
			fullscreen = true
		elif arg == "--calibrate":
			calibrating = true
		elif arg.begins_with("--layout="):
			layout_path = _abs(arg.trim_prefix("--layout="))
		elif arg.begins_with("--calibration="):
			calib_path = _abs(arg.trim_prefix("--calibration="))
		elif arg.begins_with("--screenshot="):
			screenshot_path = _abs(arg.trim_prefix("--screenshot="))
		elif arg.begins_with("--frames="):
			screenshot_frames = int(arg.trim_prefix("--frames="))
		elif arg.begins_with("--render-frames="):
			render_dir = _abs(arg.trim_prefix("--render-frames="))
		elif arg.begins_with("--render-size="):
			var wh := arg.trim_prefix("--render-size=").split("x")
			if wh.size() == 2:
				render_size = Vector2i(int(wh[0]), int(wh[1]))
		elif arg == "--paused":
			animate = false
		elif arg == "--flat":
			flat_mode = true
		elif arg == "--fit-calibration":
			refit = true
		elif arg == "--follow":
			follow = true
		elif arg.begins_with("--quality="):
			quality_override = arg.trim_prefix("--quality=")
		elif arg == "--show-fps":
			show_fps = true

	var screen := int(settings.get("screen", -1))
	if screen >= 0 and screen < DisplayServer.get_screen_count():
		DisplayServer.window_set_current_screen(screen)
	table_rect = _table_screen_rect()
	if fullscreen:
		_set_fullscreen(true)

	_build_world()
	calib = _read_json(calib_path, {})
	saved_calib = calib.duplicate(true)
	_reload_layout(true)
	if calib.is_empty() or refit:
		if calib.is_empty():
			calib = _default_calibration()
		_fit_to_tiles()
		_save_calibration()
		_notify(tr("Kalibráció a jelenlegi lapokra illesztve és elmentve: %s") % calib_path)
		print("kalibráció mentve: ", calib_path)
	_apply_camera()
	get_viewport().size_changed.connect(_on_resized)
	if render_dir != "":
		_setup_render()


## Feliratok nyelve (settings.json "ui_language", a mesélő írja): a forrásszöveg a magyar, a fordítás a mesélővel
## közös ../lang/<kód>.json {"magyar": "fordítás"}; ami nincs benne, magyar marad. tr() ezt használja.
func _load_language(code: String) -> void:
	TranslationServer.set_locale(code)
	if code == "hu":
		return
	var data = _read_json(project_dir.path_join("../lang/%s.json" % code), {})
	if not data is Dictionary:
		return
	var t := Translation.new()
	t.locale = code
	for key in data:
		if data[key] is String and data[key] != "":
			t.add_message(key, data[key])
	TranslationServer.add_translation(t)


## settings.json "lighting": {"hdri": útvonal, "ambient_energy", "ssao_intensity", "tonemap": "agx"|"aces"|"linear",
## "exposure", "sun_energy", "sun_softness_deg", "sun_color", "ambient_color"}. A HDRI csak a környezeti fényt és a tükröződést adja; a háttér marad.
func _apply_lighting(env: Environment) -> void:
	var l: Dictionary = settings.get("lighting", {})
	if l.has("hdri"):
		var img := Image.load_from_file(_abs(str(l.hdri))) if FileAccess.file_exists(_abs(str(l.hdri))) else null
		if img != null:
			var sky_mat := PanoramaSkyMaterial.new()
			sky_mat.panorama = ImageTexture.create_from_image(img)
			var sky := Sky.new()
			sky.sky_material = sky_mat
			env.sky = sky
			env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
			env.reflected_light_source = Environment.REFLECTION_SOURCE_SKY
			env.ambient_light_energy = float(l.get("ambient_energy", 0.6))
		else:
			push_warning("HDRI nem tölthető be: %s" % l.hdri)
	match str(l.get("tonemap", "linear")):
		"agx":
			env.tonemap_mode = Environment.TONE_MAPPER_AGX
		"aces":
			env.tonemap_mode = Environment.TONE_MAPPER_ACES
	env.tonemap_exposure = float(l.get("exposure", 1.0))
	var bg := BG.srgb_to_linear() * (1.0 / env.tonemap_exposure)
	bg.a = 1.0
	env.background_color = bg.linear_to_srgb()
	if l.has("ambient_energy"):
		env.ambient_light_energy = float(l.ambient_energy)
	if l.has("ssao_intensity"):
		env.ssao_intensity = float(l.ssao_intensity)
	if l.has("ambient_color"):
		env.ambient_light_color = Color(str(l.ambient_color))


func _abs(p: String) -> String:
	if p.is_absolute_path():
		return p
	return project_dir.path_join(p).simplify_path()


func _read_json(path: String, fallback) -> Variant:
	if not FileAccess.file_exists(path):
		return fallback
	var d = JSON.parse_string(FileAccess.get_file_as_string(path))
	return d if typeof(d) == TYPE_DICTIONARY else fallback


## Csak a 3D jelenet belső felbontása változik, a kalibráció és a feliratok pixelmérete nem.
func _apply_graphics() -> void:
	var quality := quality_override
	if quality.is_empty():
		quality = str(settings.get("map_quality_3d", "balanced")) if follow else "high"
	var high := quality == "high"
	var fast := quality == "fast"
	var viewport := get_viewport()
	viewport.scaling_3d_scale = 1.0 if high else (0.7 if fast else 0.85)
	var samples := int(settings.get("msaa", 4)) if high else (0 if fast else 2)
	match samples:
		2: viewport.msaa_3d = Viewport.MSAA_2X
		4: viewport.msaa_3d = Viewport.MSAA_4X
		8: viewport.msaa_3d = Viewport.MSAA_8X
		_: viewport.msaa_3d = Viewport.MSAA_DISABLED
	world_env.ssao_enabled = high and bool(settings.get("ambient_occlusion", true))
	sun.shadow_enabled = not fast
	sun.light_angular_distance = float(settings.get("lighting", {}).get("sun_softness_deg", 0.0)) if high else 0.0
	sun.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS if high else DirectionalLight3D.SHADOW_ORTHOGONAL


func _build_world() -> void:
	var env := Environment.new()
	world_env = env
	env.background_mode = Environment.BG_COLOR
	env.background_color = BG
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(1, 0.97, 0.9)
	env.ambient_light_energy = 0.38
	env.tonemap_mode = Environment.TONE_MAPPER_LINEAR
	env.ssao_radius = 0.5
	env.ssao_intensity = 1.6
	_apply_lighting(env)
	var we := WorldEnvironment.new()
	we.environment = env
	add_child(we)

	sun = DirectionalLight3D.new()
	sun.light_energy = float(settings.get("lighting", {}).get("sun_energy", 1.02))
	sun.light_color = Color(str(settings.get("lighting", {}).get("sun_color", "#fff5e0")))
	sun.directional_shadow_max_distance = 120.0
	sun.rotation_degrees = Vector3(-38, -135, 0)
	_apply_graphics()
	add_child(sun)

	tiles_root = Node3D.new()
	tiles_root.name = "Tiles"
	add_child(tiles_root)
	map_tokens_root = Node3D.new()
	map_tokens_root.name = "MapTokens"
	add_child(map_tokens_root)
	battle = BattleBuilder.new(data_dir, self)

	outline_mesh = MeshInstance3D.new()
	outline_mesh.name = "CalibrationOutlines"
	outline_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	add_child(outline_mesh)

	camera = Camera3D.new()
	camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	camera.keep_aspect = Camera3D.KEEP_HEIGHT
	camera.near = 0.05
	camera.far = 400.0
	add_child(camera)
	camera.make_current()

	var layer := CanvasLayer.new()
	add_child(layer)
	overlay = preload("res://scripts/overlay.gd").new()
	overlay.main = self
	overlay.set_anchors_preset(Control.PRESET_FULL_RECT)
	overlay.mouse_filter = Control.MOUSE_FILTER_IGNORE
	layer.add_child(overlay)


# ---------------- kamera / kalibráció ----------------

func _default_calibration() -> Dictionary:
	return {"center": [0.0, 0.0], "ortho_size": 20.0, "tilt_deg": float(settings.get("default_tilt_deg", 18.0)),
		"view_rotation_deg": 0.0}


## Az éppen használt nézet: csatában a táblákra illesztett, különben a kalibráció.
func _view() -> Dictionary:
	if calibrating:
		return calib
	if battle.active() and not battle_view.is_empty():
		return battle_view
	return map_view if follow and not map_view.is_empty() else calib


func _view_dir() -> Vector3:
	var v := _view()
	var tilt := deg_to_rad(float(v.tilt_deg))
	var d := Vector3(0.0, -cos(tilt), -sin(tilt))
	return Basis(Vector3.UP, deg_to_rad(float(v.view_rotation_deg))) * d


func _apply_camera() -> void:
	var v := _view()
	var c: Array = v.center
	var target := Vector3(float(c[0]), 0.0, -float(c[1]))
	var up := Basis(Vector3.UP, deg_to_rad(float(v.view_rotation_deg))) * Vector3(0, 0, -1)
	camera.size = float(v.ortho_size)
	camera.look_at_from_position(target - _view_dir() * 150.0, target, up)
	# A nap a nézettel együtt fordul: a fény mindig a képernyő bal felső sarka felől jön, mint a festett lapokon.
	sun.rotation_degrees = Vector3(-38.0, -135.0 + float(v.view_rotation_deg), 0.0)
	_check_overflow()
	_update_outlines()


## Csata: a kamera a látható táblákra áll (settings.json "battle_tilt_deg", "battle_zoom",
## "battle_view_rotation_deg"; a GUI Térkép fülén állítható, menet közben is).
func _fit_battle() -> void:
	battle_view = {"center": [5.0, 0.0], "ortho_size": 12.0,
		"tilt_deg": clampf(float(settings.get("battle_tilt_deg", 35.0)), 0.0, 75.0),
		"view_rotation_deg": float(settings.get("battle_view_rotation_deg", 0.0)) + drag_rotation}
	var pts := battle.visible_points()
	if not pts.is_empty():
		_fit_view(pts, battle_view)
	battle_view.ortho_size = float(battle_view.ortho_size) / maxf(0.1, float(settings.get("battle_zoom", 1.0)) * wheel_zoom)


## --follow: felülnézet a kaland összes lapjára (a rejtettekre is, ha a játék már küldte őket, így felfedéskor nem
## mozdul). A forgatás a 2D térképé: "auto" esetén 0° vagy 90°, amelyiken legalább 12%-kal nagyobb a térkép.
func _fit_map() -> void:
	var pts := []
	for t in tiles.values():
		var node: Node3D = t.node
		for c in t.geo.hexes:
			for k in 6:
				var p: Vector2 = TileBuilder.Geo.corner(c, k)
				pts.append(node.global_transform * Vector3(p.x, 0.0, -p.y))
	if pts.is_empty():
		return
	var setting := str(settings.get("map_rotation", "auto"))
	var rots := [map_rot if map_rot in [0, 90] else 0]
	if setting == "auto":
		rots.append(90 - int(rots[0]))
	elif setting.is_valid_int() and int(setting) in [0, 90, 180, 270]:
		rots = [int(setting)]
	else:
		rots = [0]
	var best := {}
	for r in rots:
		# a 2D térkép pozitív (az óramutatóval ellentétes) forgatása itt a kamera ellentétes irányú fordítása
		var v := {"center": [0.0, 0.0], "ortho_size": 20.0, "tilt_deg": 0.0, "view_rotation_deg": float(-r), "rot": r}
		_fit_view(pts, v)
		if best.is_empty() or float(v.ortho_size) * 1.12 < float(best.ortho_size):
			best = v
	map_rot = int(best.rot)
	best.ortho_size = float(best.ortho_size) / maxf(0.1, float(settings.get("battle_zoom", 1.0)))
	map_view = best


func _poll_settings() -> void:
	var body := _file_body(project_dir.path_join("settings.json"))
	if body.is_empty() or body == settings_body:
		return
	settings_body = body
	var fresh = JSON.parse_string(body)
	if not fresh is Dictionary or fresh.is_empty():
		return
	var quality_changed: bool = fresh.get("map_quality_3d") != settings.get("map_quality_3d")
	settings = fresh
	if follow and quality_changed and quality_override.is_empty():
		_apply_graphics()
	_update_map_tokens_visibility()
	if battle.active():
		_fit_battle()
		_apply_camera()
	elif follow:
		_fit_map()
		_apply_camera()
	_update_outlines()


func _visible_world_points() -> Array:
	var pts := battle.visible_points() if battle.active() else []
	for t in tiles.values():
		if not t.entry.visible:
			continue
		var node: Node3D = t.node
		for c in t.geo.hexes:
			for k in 6:
				var p: Vector2 = TileBuilder.Geo.corner(c, k)
				pts.append(node.global_transform * Vector3(p.x, 0.0, -p.y))
	return pts


## Csak kifejezett kérésre (első indítás, vagy F a kalibrációban): a kamerát a látható lapokra illeszti.
func _fit_to_tiles() -> void:
	var pts := _visible_world_points()
	if pts.is_empty():
		return
	_fit_view(pts, calib)


## v ("center", "ortho_size") illesztése a pontokra, v dőlésével és forgatásával.
func _fit_view(pts: Array, v: Dictionary) -> void:
	var up0 := Basis(Vector3.UP, deg_to_rad(float(v.view_rotation_deg))) * Vector3(0, 0, -1)
	var tilt := deg_to_rad(float(v.tilt_deg))
	var d := Basis(Vector3.UP, deg_to_rad(float(v.view_rotation_deg))) * Vector3(0.0, -cos(tilt), -sin(tilt))
	camera.look_at_from_position(-d * 150.0, Vector3.ZERO, up0)
	var b := camera.global_transform.basis
	var right := b.x
	var up := b.y
	var lo := Vector2(INF, INF)
	var hi := Vector2(-INF, -INF)
	for p in pts:
		var q := Vector2(p.dot(right), p.dot(up))
		lo = lo.min(q)
		hi = hi.max(q)
	var mid := (lo + hi) / 2.0
	var mid3: Vector3 = right * mid.x + up * mid.y
	var ground := mid3 - d * (mid3.y / d.y)
	v.center = [ground.x, -ground.z]
	var vp := get_viewport().get_visible_rect().size
	var margin := 1.0 + 2.0 * float(settings.get("fit_margin", 0.06))
	v.ortho_size = maxf(hi.y - lo.y, (hi.x - lo.x) * vp.y / vp.x) * margin


func _save_calibration() -> void:
	var vp := get_viewport().get_visible_rect().size
	calib.screen_size = [vp.x, vp.y]
	calib.saved_at = Time.get_datetime_string_from_system()
	_apply_camera()
	calib.ground_to_screen = _ground_to_screen()
	var f := FileAccess.open(calib_path, FileAccess.WRITE)
	f.store_string(JSON.stringify(calib, " "))
	f.close()
	saved_calib = calib.duplicate(true)


## A talajsík (y = 0) -> képernyőpixel affin leképezése: [[a, b, c], [d, e, f]], x' = a*x + b*y + c.
func _ground_to_screen() -> Array:
	var o := camera.unproject_position(Vector3(0, 0, 0))
	var ex := camera.unproject_position(Vector3(1, 0, 0)) - o
	var ey := camera.unproject_position(Vector3(0, 0, -1)) - o
	return [[ex.x, ey.x, o.x], [ex.y, ey.y, o.y]]


func _on_resized() -> void:
	if follow:
		_fit_map()
	_apply_camera()


# ---------------- elrendezés ----------------

func _file_body(path: String) -> String:
	return FileAccess.get_file_as_string(path) if FileAccess.file_exists(path) else ""


func _reload_layout(force := false) -> void:
	# A fájl mtime-ja másodperc pontosságú; egy másodpercen belül több jelző is változhat.
	var body := _file_body(layout_path)
	if not force and body == layout_body:
		return
	layout_body = body
	var res := Layout.parse(body, layout_path)
	errors = res.errors
	var seen := {}
	for entry in res.tiles:
		seen[entry.id] = true
		_upsert_tile(entry)
	for id in tiles.keys():
		if not seen.has(id):
			tiles[id].node.queue_free()
			tiles.erase(id)
	var b = res.raw.get("battle")
	battle.sync(b)
	_sync_map_tokens([] if battle.active() else res.map_tokens)
	var sig := JSON.stringify([b.get("scene"), b.get("boards")]) if typeof(b) == TYPE_DICTIONARY else ""
	if sig != battle_sig:
		battle_sig = sig
		if battle.active():
			_fit_battle()
			print("csatatér: %s, %d tábla, %d tereptárgy" % [battle.scene_name, battle.boards.size(), battle.terrain.size()])
		if camera != null and not calib.is_empty():
			_apply_camera()
	if follow and camera != null:
		_fit_map()
		_apply_camera()
	_collect_warnings()
	_check_overflow()
	_update_outlines()


func _sync_map_tokens(entries: Array) -> void:
	var seen := {}
	for entry in entries:
		if not bool(entry.get("visible", true)):
			continue
		var id = entry.id
		seen[id] = true
		var current = map_tokens.get(id)
		if current != null:
			if current.entry == entry:
				continue
			map_tokens_root.remove_child(current.node)
			current.node.queue_free()
		var node := BattleBuilder.make_token(entry, data_dir, true)
		map_tokens_root.add_child(node)
		map_tokens[id] = {"entry": entry, "node": node}
	for id in map_tokens.keys():
		if not seen.has(id):
			var node: Node3D = map_tokens[id].node
			map_tokens_root.remove_child(node)
			node.queue_free()
			map_tokens.erase(id)
	_update_map_tokens_visibility()


func _update_map_tokens_visibility() -> void:
	map_tokens_root.visible = bool(settings.get("map_tokens_3d", true)) and not battle.active()


func _upsert_tile(entry: Dictionary) -> void:
	var sig := Layout.signature(entry)
	var t = tiles.get(entry.id)
	if t != null and t.sig == sig:
		t.entry = entry
		t.node.visible = bool(entry.visible)
		var explored := bool(entry.get("explored", true))
		if explored != t.explored:
			t.explored = explored
			var ground := t.node.get_node_or_null("Ground") as MeshInstance3D
			if ground != null and ground.material_override is ShaderMaterial:
				ground.material_override.set_shader_parameter("sepia", 0.0 if explored else 1.0)
		return
	if t != null:
		t.node.queue_free()
	var built := TileBuilder.build(entry, data_dir, project_dir, settings.get("tile_defaults", {}), flat_mode)
	var node: Node3D = built.node
	node.visible = bool(entry.visible)
	tiles_root.add_child(node)
	print("lap %s (%s): %s" % [entry.code, built.mode, _describe(node)])
	tiles[entry.id] = {"sig": sig, "node": node, "mode": built.mode, "entry": entry, "geo": built.geo,
		"pad_heights": built.get("pad_heights", []), "warnings": built.warnings,
		"explored": bool(entry.get("explored", true))}


func _describe(node: Node3D) -> String:
	var parts := PackedStringArray()
	var ground := node.get_node_or_null("Ground") as MeshInstance3D
	if ground != null:
		var aabb := ground.mesh.get_aabb()
		parts.append("terep %.3f..%.3f" % [aabb.position.y, aabb.end.y])
	var trees := 0
	var rocks := 0
	var grass := 0
	for child in node.get_children():
		if child is MultiMeshInstance3D and child.name.begins_with("Canopies"):
			trees += child.multimesh.instance_count
		elif child is MultiMeshInstance3D and child.name.begins_with("Rocks"):
			rocks += child.multimesh.instance_count
		elif child is MultiMeshInstance3D and child.name == "Grass":
			grass += child.multimesh.instance_count
	parts.append("%d fa" % trees)
	if rocks > 0:
		parts.append("%d szikla" % rocks)
	if grass > 0:
		parts.append("%d fűcsomó" % grass)
	parts.append("víz" if node.get_node_or_null("Water") else "nincs víz")
	return ", ".join(parts)


func _rebuild_all() -> void:
	for t in tiles.values():
		t.node.queue_free()
	tiles.clear()
	_reload_layout(true)


## warnings: minden asset-megjegyzés (kalibrációban látszik); alerts: hiányzó lapkép (mindig látszik).
func _collect_warnings() -> void:
	warnings = PackedStringArray()
	alerts = PackedStringArray()
	for t in tiles.values():
		if t.entry.visible:
			warnings.append_array(t.warnings)
			if t.mode == "hex":
				alerts.append_array(t.warnings)
	alerts.append_array(battle.warnings)


## Lap a rögzített képernyőterületen kívül: jelzés, de a kamera NEM mozdul.
func _check_overflow() -> void:
	overflow = PackedStringArray()
	if camera == null or (follow and not calibrating):
		return
	var rect := get_viewport().get_visible_rect()
	for t in tiles.values():
		if not t.entry.visible:
			continue
		for c in t.geo.hexes:
			var p: Vector3 = t.node.global_transform * Vector3(c.x, 0.0, -c.y)
			if not rect.has_point(camera.unproject_position(p)):
				overflow.append(t.entry.code)
				break


# ---------------- kalibrációs rajzok ----------------

func _update_outlines() -> void:
	if not calibrating:
		outline_mesh.mesh = _hidden_outlines() if bool(settings.get("dev_mode", false)) and not battle.active() else null
		return
	var im := ImmediateMesh.new()
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.vertex_color_use_as_albedo = true
	mat.no_depth_test = true
	im.surface_begin(Mesh.PRIMITIVE_LINES, mat)
	var palette := [Color(1, 0.3, 0.3), Color(0.3, 0.8, 1), Color(1, 0.85, 0.2), Color(0.5, 1, 0.4), Color(1, 0.5, 1)]
	var i := 0
	for t in tiles.values():
		if not t.entry.visible:
			continue
		var col: Color = palette[i % palette.size()]
		i += 1
		var node: Node3D = t.node
		for e in t.geo.outer:
			for p in e:
				im.surface_set_color(col)
				im.surface_add_vertex(node.global_transform * Vector3(p.x, 0.002, -p.y))
	im.surface_end()
	outline_mesh.mesh = im


## Fejlesztés mód (settings.json "dev_mode", a mesélő írja): a még rejtett lapok külső széle szaggatott kék
## vonallal, mint a 2D térképen (vastagsága 0,04 egység, szaggatása 6 + 4 képernyőpixel).
func _hidden_outlines() -> Mesh:
	var vp := get_viewport().get_visible_rect().size
	var px := float(_view().ortho_size) / maxf(1.0, vp.y)
	var half := maxf(0.02, px * 0.5)
	var dash := 6.0 * px
	var gap := 4.0 * px
	var im := ImmediateMesh.new()
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = Color("#5fb8d9")
	mat.no_depth_test = true
	mat.cull_mode = BaseMaterial3D.CULL_DISABLED
	var verts := PackedVector3Array()
	for t in tiles.values():
		if t.entry.visible:
			continue
		var node: Node3D = t.node
		for e in t.geo.outer:
			var a: Vector3 = node.global_transform * Vector3(e[0].x, 0.01, -e[0].y)
			var b: Vector3 = node.global_transform * Vector3(e[1].x, 0.01, -e[1].y)
			var len := a.distance_to(b)
			var dir := (b - a) / maxf(len, 0.0001)
			var side := Vector3(-dir.z, 0.0, dir.x) * half
			var s := 0.0
			while s < len:
				var p0 := a + dir * s
				var p1 := a + dir * minf(s + dash, len)
				verts.append_array([p0 - side, p0 + side, p1 + side, p0 - side, p1 + side, p1 - side])
				s += dash + gap
	if verts.is_empty():
		return null
	im.surface_begin(Mesh.PRIMITIVE_TRIANGLES, mat)
	for v in verts:
		im.surface_add_vertex(v)
	im.surface_end()
	return im


# ---------------- futás ----------------

func _process(delta: float) -> void:
	if animate:
		anim_time += delta
	RenderingServer.global_shader_parameter_set("anim_time", anim_time)
	battle.tick(Time.get_ticks_msec() / 1000.0)
	poll_left -= delta
	if poll_left <= 0.0:
		poll_left = POLL_S
		_reload_layout()
		_poll_settings()
	if notice_left > 0.0:
		notice_left -= delta
	overlay.queue_redraw()
	if screenshot_path != "":
		screenshot_frames -= 1
		if screenshot_frames <= 0:
			var path := screenshot_path
			screenshot_path = ""
			await RenderingServer.frame_post_draw
			get_viewport().get_texture().get_image().save_png(path)
			print("képernyőkép: ", path)
			get_tree().quit()


## Offline videókimenet az ablakmérettől függetlenül (a Movie Maker az ablak méretében ment):
## ugyanaz a világ és kamera egy render_size méretű SubViewportban, képkockánként <render_dir>/f00000.png.
## Fix időlépéshez --fixed-fps N, a hosszhoz --quit-after N kell mellé.
func _setup_render() -> void:
	DirAccess.make_dir_recursive_absolute(render_dir)
	render_view = SubViewport.new()
	render_view.size = render_size
	render_view.world_3d = get_viewport().find_world_3d()
	render_view.msaa_3d = get_viewport().msaa_3d
	render_view.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	add_child(render_view)
	render_cam = Camera3D.new()
	render_cam.projection = camera.projection
	render_cam.keep_aspect = camera.keep_aspect
	render_cam.near = camera.near
	render_cam.far = camera.far
	render_view.add_child(render_cam)
	render_cam.current = true
	RenderingServer.frame_post_draw.connect(_save_render_frame)


func _save_render_frame() -> void:
	render_cam.size = camera.size
	render_cam.global_transform = camera.global_transform
	if render_frame > 0:
		render_view.get_texture().get_image().save_png(render_dir.path_join("f%05d.png" % (render_frame - 1)))
	render_frame += 1


func _notify(text: String) -> void:
	notice = text
	notice_left = 6.0


func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventMouseMotion and event.button_mask & MOUSE_BUTTON_MASK_RIGHT and battle.active() \
			and not calibrating:
		drag_rotation = fmod(drag_rotation - event.relative.x * 0.4, 360.0)
		_fit_battle()
		_apply_camera()
		return
	if event is InputEventMouseButton and event.pressed and battle.active() and not calibrating:
		if event.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN, MOUSE_BUTTON_MIDDLE]:
			if event.button_index == MOUSE_BUTTON_MIDDLE:
				wheel_zoom = 1.0
				drag_rotation = 0.0
			else:
				wheel_zoom = clampf(wheel_zoom * (1.1 if event.button_index == MOUSE_BUTTON_WHEEL_UP else 1 / 1.1),
					0.5, 4.0)
			_fit_battle()
			_apply_camera()
			return
	if not (event is InputEventKey and event.pressed and not event.echo):
		return
	var k: int = event.keycode
	if k == KEY_Q and event.ctrl_pressed:
		get_tree().quit()
	elif k == KEY_F11:
		_set_fullscreen(not _is_fullscreen())
	elif k == KEY_P or k == KEY_SPACE:
		animate = not animate
		_notify(tr("Animáció: fut") if animate else tr("Animáció: szünetel"))
	elif k == KEY_F2:
		calibrating = not calibrating
		if not calibrating:
			calib = saved_calib.duplicate(true)
			_apply_camera()
		_update_outlines()
	elif k == KEY_F3:
		flat_mode = not flat_mode
		_rebuild_all()
		_notify(tr("Lapok: 2D (sík)") if flat_mode else tr("Lapok: 3D"))
	elif calibrating:
		_calibration_key(event)
	elif k == KEY_ESCAPE and _is_fullscreen():
		_set_fullscreen(false)


## The ParaFactor Board launcher's table screen: the part of the table monitor its frame leaves visible. "visible"
## is in Windows desktop pixels; Godot counts from the top-left corner of all monitors ("desktop_origin").
func _table_screen_rect() -> Rect2i:
	var raw := OS.get_environment("KERET_TABLE_SCREEN")
	var data = JSON.parse_string(raw) if raw != "" else null
	if typeof(data) != TYPE_DICTIONARY or not data.get("connected", false):
		return Rect2i()
	var v: Array = data.get("visible", [])
	var o: Array = data.get("desktop_origin", [0, 0])
	if v.size() != 4 or o.size() != 2:
		return Rect2i()
	return Rect2i(int(v[0]) - int(o[0]), int(v[1]) - int(o[1]), int(v[2]), int(v[3]))


func _is_fullscreen() -> bool:
	return table_full or DisplayServer.window_get_mode() == DisplayServer.WINDOW_MODE_FULLSCREEN


## Full screen: with a table screen a borderless window over its visible part, otherwise Godot's own full screen.
func _set_fullscreen(on: bool) -> void:
	if not table_rect.has_area():
		DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_FULLSCREEN if on else DisplayServer.WINDOW_MODE_WINDOWED)
		return
	if on == table_full:
		return
	if on:
		DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_WINDOWED)
		windowed_rect = Rect2i(DisplayServer.window_get_position(), DisplayServer.window_get_size())
		DisplayServer.window_set_flag(DisplayServer.WINDOW_FLAG_BORDERLESS, true)
		DisplayServer.window_set_flag(DisplayServer.WINDOW_FLAG_ALWAYS_ON_TOP, true)   # above a taskbar there
		DisplayServer.window_set_position(table_rect.position)
		DisplayServer.window_set_size(table_rect.size)
	else:
		DisplayServer.window_set_flag(DisplayServer.WINDOW_FLAG_ALWAYS_ON_TOP, false)
		DisplayServer.window_set_flag(DisplayServer.WINDOW_FLAG_BORDERLESS, false)
		DisplayServer.window_set_size(windowed_rect.size)
		DisplayServer.window_set_position(windowed_rect.position)
	table_full = on


func _calibration_key(event: InputEventKey) -> void:
	var step := float(calib.ortho_size) * (0.002 if event.shift_pressed else 0.02)
	var c: Array = calib.center
	var r := deg_to_rad(float(calib.view_rotation_deg))
	var right := Vector2(cos(r), sin(r))
	var fwd := Vector2(-sin(r), cos(r))
	match event.keycode:
		KEY_LEFT: calib.center = [c[0] - right.x * step, c[1] - right.y * step]
		KEY_RIGHT: calib.center = [c[0] + right.x * step, c[1] + right.y * step]
		KEY_UP: calib.center = [c[0] + fwd.x * step, c[1] + fwd.y * step]
		KEY_DOWN: calib.center = [c[0] - fwd.x * step, c[1] - fwd.y * step]
		KEY_EQUAL, KEY_KP_ADD, KEY_PLUS: calib.ortho_size = float(calib.ortho_size) / (1.002 if event.shift_pressed else 1.02)
		KEY_MINUS, KEY_KP_SUBTRACT: calib.ortho_size = float(calib.ortho_size) * (1.002 if event.shift_pressed else 1.02)
		KEY_PAGEUP: calib.tilt_deg = clampf(float(calib.tilt_deg) + 1.0, 0.0, 45.0)
		KEY_PAGEDOWN: calib.tilt_deg = clampf(float(calib.tilt_deg) - 1.0, 0.0, 45.0)
		KEY_R: calib.view_rotation_deg = fmod(float(calib.view_rotation_deg) + 90.0, 360.0)
		KEY_F: _fit_to_tiles()
		KEY_ENTER, KEY_KP_ENTER:
			_save_calibration()
			_notify(tr("Kalibráció elmentve: %s") % calib_path)
		KEY_ESCAPE:
			calib = saved_calib.duplicate(true)
			_notify(tr("Kalibráció: változások elvetve"))
		_: return
	_apply_camera()
