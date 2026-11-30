extends SceneTree
## Impostor-sütés: egy fa (glTF) képe N irányból, a kamera dőlésszögéből, rácsba rendezve.
##
##   Godot --path jime3d -s res://tools/bake_impostors.gd -- [--tilt=18] [--frames=16] [--px=256] [név ...]
##
## Bemenet: thirdparty/polyhaven/<név>/<név>_1k.gltf (+ textures/*_alpha_1k.png a levelekhez).
## Kimenet: impostors/<név>_albedo.png (szín, a környezeti fény és az SSAO önárnyékával),
##          impostors/<név>_normal.png (nézettérbeli normál, 0..1-re kódolva), impostors/<név>.json.
## Ablakos futás kell (a --headless nem renderel). Csak egyszer kell lefuttatni; futás közben a képek kellenek.

const TREES := ["fir_sapling_medium", "island_tree_02", "tree_small_02"]

const BAKE_LIT := """
shader_type spatial;
render_mode cull_disabled, specular_disabled;
uniform sampler2D albedo_tex : source_color, filter_linear_mipmap;
uniform sampler2D alpha_tex : hint_default_white, filter_linear_mipmap;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap;
uniform bool use_alpha = false;
uniform bool has_normal = false;
void fragment() {
	if (use_alpha && texture(alpha_tex, UV).r < 0.5) discard;
	ALBEDO = texture(albedo_tex, UV).rgb;
	if (has_normal) NORMAL_MAP = texture(normal_tex, UV).rgb;
	ROUGHNESS = 1.0;
}
"""

const BAKE_NORMAL := """
shader_type spatial;
render_mode cull_disabled, unshaded;
uniform sampler2D alpha_tex : hint_default_white, filter_linear_mipmap;
uniform sampler2D normal_tex : hint_normal, filter_linear_mipmap;
uniform bool use_alpha = false;
uniform bool has_normal = false;
vec3 to_linear(vec3 c) {
	return mix(c / 12.92, pow((c + 0.055) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
}
void fragment() {
	if (use_alpha && texture(alpha_tex, UV).r < 0.5) discard;
	vec3 n = normalize(NORMAL);
	if (has_normal) {
		vec3 m = texture(normal_tex, UV).rgb * 2.0 - 1.0;
		n = normalize(TANGENT * m.x + BINORMAL * m.y + n * m.z);
	}
	if (!FRONT_FACING) n = -n;
	ALBEDO = to_linear(n * 0.5 + 0.5);
}
"""

var tilt := 18.0
var frames := 16
var px := 256


func _initialize() -> void:
	var names := []
	for a in OS.get_cmdline_user_args():
		if a.begins_with("--tilt="):
			tilt = float(a.get_slice("=", 1))
		elif a.begins_with("--frames="):
			frames = int(a.get_slice("=", 1))
		elif a.begins_with("--px="):
			px = int(a.get_slice("=", 1))
		else:
			names.append(a)
	if names.is_empty():
		names = TREES
	_run.call_deferred(names)


func _run(names: Array) -> void:
	var base := ProjectSettings.globalize_path("res://")
	DirAccess.make_dir_recursive_absolute(base.path_join("impostors"))
	for n in names:
		var ok: bool = await _bake(base, str(n))
		print("%s: %s" % [n, "kész" if ok else "HIBA"])
	quit()


func _bake(base: String, tree_name: String) -> bool:
	var dir := base.path_join("thirdparty/polyhaven").path_join(tree_name)
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	state.base_path = dir
	if doc.append_from_file(dir.path_join(tree_name + "_1k.gltf"), state) != OK:
		return false
	var model := doc.generate_scene(state) as Node3D
	if model == null:
		return false

	var vp := SubViewport.new()
	vp.size = Vector2i(px * 2, px * 2)
	vp.transparent_bg = true
	vp.own_world_3d = true
	vp.msaa_3d = Viewport.MSAA_DISABLED
	vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	root.add_child(vp)
	var env := Environment.new()
	env.background_mode = Environment.BG_CLEAR_COLOR
	env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.ambient_light_color = Color.WHITE
	env.ambient_light_energy = 1.0
	env.tonemap_mode = Environment.TONE_MAPPER_LINEAR
	env.ssao_enabled = true
	env.ssao_radius = 1.2
	env.ssao_intensity = 2.5
	var we := WorldEnvironment.new()
	we.environment = env
	vp.add_child(we)
	vp.add_child(model)
	var cam := Camera3D.new()
	cam.projection = Camera3D.PROJECTION_ORTHOGONAL
	cam.near = 0.01
	cam.far = 1000.0
	vp.add_child(cam)
	cam.make_current()

	var lit := Shader.new()
	lit.code = BAKE_LIT
	var nrm := Shader.new()
	nrm.code = BAKE_NORMAL
	var meshes := []
	_collect(model, meshes)
	var mats_lit := []
	var mats_nrm := []
	var box := AABB()
	var first := true
	for mi in meshes:
		var m: MeshInstance3D = mi
		var b := m.global_transform * m.mesh.get_aabb()
		box = b if first else box.merge(b)
		first = false
		var per_lit := []
		var per_nrm := []
		for s in m.mesh.get_surface_count():
			var src := m.mesh.surface_get_material(s) as BaseMaterial3D
			var alpha_path := dir.path_join("textures/%s_alpha_1k.png" % (src.resource_name if src else ""))
			var alpha: Texture2D = null
			if FileAccess.file_exists(alpha_path):
				alpha = ImageTexture.create_from_image(_mip(Image.load_from_file(alpha_path)))
			var ml := ShaderMaterial.new()
			ml.shader = lit
			var mn := ShaderMaterial.new()
			mn.shader = nrm
			for mm in [ml, mn]:
				mm.set_shader_parameter("use_alpha", alpha != null)
				mm.set_shader_parameter("alpha_tex", alpha)
				if src != null and src.normal_texture != null:
					mm.set_shader_parameter("has_normal", true)
					mm.set_shader_parameter("normal_tex", src.normal_texture)
			if src != null:
				ml.set_shader_parameter("albedo_tex", src.albedo_texture)
			per_lit.append(ml)
			per_nrm.append(mn)
		mats_lit.append(per_lit)
		mats_nrm.append(per_nrm)
	if first:
		return false

	var t := deg_to_rad(tilt)
	var h := box.size.y
	var dxz := Vector2(box.size.x, box.size.z).length()
	var size := 1.04 * maxf(dxz, dxz * cos(t) + h * sin(t))
	var centre := box.get_center()
	cam.size = size
	var grid := int(ceil(sqrt(frames)))
	var atlas_lit := Image.create_empty(grid * px, grid * px, false, Image.FORMAT_RGBA8)
	var atlas_nrm := Image.create_empty(grid * px, grid * px, false, Image.FORMAT_RGBA8)
	for k in frames:
		var phi := TAU * k / frames
		var d := Basis(Vector3.UP, phi) * Vector3(0.0, -cos(t), -sin(t))
		var up := Basis(Vector3.UP, phi) * Vector3(0.0, 0.0, -1.0)
		cam.look_at_from_position(centre - d * 200.0, centre, up)
		var cell := Vector2i((k % grid) * px, (k / grid) * px)
		for pass_i in 2:
			_assign(meshes, mats_lit if pass_i == 0 else mats_nrm)
			env.ssao_enabled = pass_i == 0
			for i in 3:
				await RenderingServer.frame_post_draw
			var img := vp.get_texture().get_image()
			img.convert(Image.FORMAT_RGBA8)
			img = _half(img)
			(atlas_lit if pass_i == 0 else atlas_nrm).blit_rect(img, Rect2i(Vector2i.ZERO, img.get_size()), cell)
	_bleed(atlas_lit)
	_bleed(atlas_nrm)
	var out := base.path_join("impostors").path_join(tree_name)
	atlas_lit.save_png(out + "_albedo.png")
	atlas_nrm.save_png(out + "_normal.png")
	var base_y := box.position.y
	var meta := {"source": "https://polyhaven.com/a/" + tree_name, "license": "CC0", "frames": frames, "grid": grid,
		"frame_px": px, "tilt_deg": tilt, "height": h, "frame_size": size / h,
		"centre": [centre.x / h, (centre.y - base_y) / h, centre.z / h]}
	var f := FileAccess.open(out + ".json", FileAccess.WRITE)
	f.store_string(JSON.stringify(meta, " "))
	f.close()
	vp.queue_free()
	return true


func _collect(n: Node, out: Array) -> void:
	if n is MeshInstance3D and (n as MeshInstance3D).mesh != null:
		out.append(n)
	for c in n.get_children():
		_collect(c, out)


func _assign(meshes: Array, mats: Array) -> void:
	for i in meshes.size():
		var m: MeshInstance3D = meshes[i]
		for s in mats[i].size():
			m.set_surface_override_material(s, mats[i][s])


## 2× kicsinyítés: a szín a fedett képpontok átlaga (nem sötétedik a szegély), a fedettség ×LEAF_DENSITY,
## hogy a képpontnál kisebb levelek is összefüggő lombnak látsszanak.
const LEAF_DENSITY := 2.6

func _half(src: Image) -> Image:
	var w := src.get_width() / 2
	var h := src.get_height() / 2
	var out := Image.create_empty(w, h, false, Image.FORMAT_RGBA8)
	for y in h:
		for x in w:
			var acc := Color(0, 0, 0, 0)
			var n := 0
			for o in [Vector2i(0, 0), Vector2i(1, 0), Vector2i(0, 1), Vector2i(1, 1)]:
				var c := src.get_pixel(x * 2 + o.x, y * 2 + o.y)
				if c.a > 0.5:
					acc += Color(c.r, c.g, c.b, 0.0)
					n += 1
			if n > 0:
				out.set_pixel(x, y, Color(acc.r / n, acc.g / n, acc.b / n, minf(1.0, n / 4.0 * LEAF_DENSITY)))
	return out


func _mip(img: Image) -> Image:
	if img.is_compressed():
		img.decompress()
	img.generate_mipmaps()
	return img


## Az átlátszó képpontokba átfolyatja a szomszéd színét, hogy a mipmap ne adjon sötét szegélyt.
func _bleed(img: Image) -> void:
	var w := img.get_width()
	var h := img.get_height()
	var filled := PackedByteArray()
	filled.resize(w * h)
	for y in h:
		for x in w:
			filled[y * w + x] = 1 if img.get_pixel(x, y).a > 0.0 else 0
	for it in 6:
		var src := img.duplicate() as Image
		var was := filled.duplicate()
		for y in h:
			for x in w:
				if was[y * w + x] == 1:
					continue
				var acc := Color(0, 0, 0, 0)
				var n := 0
				for o in [Vector2i(1, 0), Vector2i(-1, 0), Vector2i(0, 1), Vector2i(0, -1)]:
					var q: Vector2i = Vector2i(x, y) + o
					if q.x < 0 or q.y < 0 or q.x >= w or q.y >= h or was[q.y * w + q.x] == 0:
						continue
					var c := src.get_pixel(q.x, q.y)
					acc += Color(c.r, c.g, c.b, 0.0)
					n += 1
				if n > 0:
					img.set_pixel(x, y, Color(acc.r / n, acc.g / n, acc.b / n, 0.0))
					filled[y * w + x] = 1
