extends SceneTree
## A csatatér 3D assetjei felülnézetből, a 2D térképnek (narrator/map_view.py, "3D csatatér" kapcsoló).
##
##   Godot --path jime3d --script res://tools/render_battle_sprites.gd
##
## Bemenet: data/3d/battle (tools/export_battle_3d.py). Kimenet: data/map/battle3d/
##   terrain_<fajta>.png  a tárgy a forgópontja körül középre igazítva, átlátszó háttérrel
##                        (a tábortűz: terrain_fire_0..7.png, a láng képkockái);
##   board<n>_<skin>.png  a tábla a környezetével (a keret a skint követi), a tábla közepére igazítva;
##   index.json  méretek világegységben: kép felfelé = világ +y.

const TERRAIN_PPU := 128.0
const BOARD_PPU := 96.0
const BOARD_MARGIN := 2.0
const FIRE_FRAMES := 8
const FIRE_FPS := 10.0

var out_dir := ""
var view: SubViewport
var cam: Camera3D


func _initialize() -> void:
	_run()


func _run() -> void:
	var project := ProjectSettings.globalize_path("res://")
	var data_dir := project.path_join("../data").simplify_path()
	out_dir = data_dir.path_join("map/battle3d")
	DirAccess.make_dir_recursive_absolute(out_dir)
	view = SubViewport.new()
	view.own_world_3d = true
	view.transparent_bg = true
	view.msaa_3d = Viewport.MSAA_4X
	view.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	root.add_child(view)
	var env := Environment.new()
	env.background_mode = Environment.BG_CLEAR_COLOR
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color(1, 0.97, 0.9)
	env.ambient_light_energy = 0.45
	var we := WorldEnvironment.new()
	we.environment = env
	view.add_child(we)
	var sun := DirectionalLight3D.new()
	sun.light_energy = 1.02
	sun.light_color = Color("#fff5e0")
	sun.shadow_enabled = true
	sun.rotation_degrees = Vector3(-55, -135, 0)
	view.add_child(sun)
	cam = Camera3D.new()
	cam.projection = Camera3D.PROJECTION_ORTHOGONAL
	cam.keep_aspect = Camera3D.KEEP_HEIGHT
	cam.near = 0.05
	cam.far = 200.0
	view.add_child(cam)
	cam.current = true

	var holder := Node3D.new()
	view.add_child(holder)
	var builder := BattleBuilder.new(data_dir, holder)
	var index := {"version": 1, "units": "jime_world", "terrain": {}, "boards": {}}

	for kind in builder.index.get("terrain", {}):
		var node := builder._instance(str(builder.index.terrain[kind].file))
		if node == null:
			continue
		holder.add_child(node)
		var box := _aabb(node, Transform3D.IDENTITY)
		var hx := maxf(absf(box.position.x), absf(box.end.x)) + 0.05
		var hz := maxf(absf(box.position.z), absf(box.end.z)) + 0.05
		builder.decorate(str(kind), node)
		var animated := node.get_node_or_null("Flame") != null
		var stem := "terrain_%s" % str(kind).trim_prefix("Terrain_").to_lower()
		var files := []
		for k in (FIRE_FRAMES if animated else 1):
			var file := "%s_%d.png" % [stem, k] if animated else stem + ".png"
			await _shoot(Vector3.ZERO, Vector2(hx * 2.0, hz * 2.0), TERRAIN_PPU, out_dir.path_join(file), animated)
			files.append(file)
		index.terrain[kind] = {"file": files[0], "width": hx * 2.0, "height": hz * 2.0}
		if animated:
			index.terrain[kind].frames = files
			index.terrain[kind].fps = FIRE_FPS
		node.free()

	var centres: Array = builder.index.get("board_centres", [[0.0, 0.0], [10.0, 0.0]])
	var size := float(builder.index.get("board_size", 10.0)) + 2.0 * BOARD_MARGIN
	for i in centres.size():
		for skin in builder.index.get("skins", {}):
			builder.clear()
			builder.sync({"scene": "forest", "boards": [{"index": i, "skin": skin, "visible": true}], "terrain": []})
			var c: Array = centres[i]
			var file := "board%d_%s.png" % [i + 1, str(skin).to_lower()]
			await _shoot(Vector3(float(c[0]), 0.0, -float(c[1])), Vector2(size, size), BOARD_PPU,
				out_dir.path_join(file))
			index.boards["%d/%s" % [i, skin]] = {"file": file, "width": size, "height": size}
	builder.clear()

	var f := FileAccess.open(out_dir.path_join("index.json"), FileAccess.WRITE)
	f.store_string(JSON.stringify(index, " "))
	f.close()
	print("kész: %d tereptárgy, %d tábla -> %s" % [index.terrain.size(), index.boards.size(), out_dir])
	quit()


## glow: additív effekt (láng) átlátszó háttéren nem ír alfát; ott az alfa a fényességből jön.
func _shoot(centre: Vector3, size: Vector2, ppu: float, path: String, glow := false) -> void:
	view.size = Vector2i(ceili(size.x * ppu), ceili(size.y * ppu))
	cam.size = size.y
	cam.look_at_from_position(centre + Vector3(0, 60, 0), centre, Vector3(0, 0, -1))
	for k in (6 if glow else 4):
		await RenderingServer.frame_post_draw
	var img := view.get_texture().get_image()
	if glow:
		img.convert(Image.FORMAT_RGBA8)
		for y in img.get_height():
			for x in img.get_width():
				var c := img.get_pixel(x, y)
				var lum := maxf(c.r, maxf(c.g, c.b))
				if c.a < 0.99 and lum > 0.02:
					var a := maxf(c.a, minf(1.0, lum * 1.4))
					img.set_pixel(x, y, Color(c.r / a, c.g / a, c.b / a, a) if a > c.a else c)
	img.save_png(path)


static func _aabb(node: Node, xf: Transform3D) -> AABB:
	var out := AABB()
	var first := true
	var t := xf * (node as Node3D).transform if node is Node3D else xf
	if node is MeshInstance3D and (node as MeshInstance3D).mesh != null:
		out = t * (node as MeshInstance3D).mesh.get_aabb()
		first = false
	for c in node.get_children():
		var b := _aabb(c, t)
		if b.size == Vector3.ZERO:
			continue
		out = b if first else out.merge(b)
		first = false
	return out
