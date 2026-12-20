extends SceneTree
## Godot --path jime3d --headless --script res://tests/test_map_tokens.gd
## Ablakkal futtatva a képponton is ellenőrzi, hogy a jelző a terep elé kerül.

class TestMap extends "res://scripts/main.gd":
	var files := {}

	func _ready() -> void:
		project_dir = ProjectSettings.globalize_path("res://")
		data_dir = project_dir.path_join("../data")
		layout_path = "test_layout.json"
		calib = _default_calibration()
		calib.tilt_deg = 0.0
		calib.ortho_size = 5.0
		_build_world()
		_apply_camera()
		set_process(false)

	func _file_body(path: String) -> String:
		return files.get(path.get_file(), "")


var failed := false


func _initialize() -> void:
	call_deferred("_test")


func _expect(condition: bool, message: String) -> void:
	if not condition:
		push_error(message)
		failed = true


func _test() -> void:
	var map := TestMap.new()
	root.add_child(map)
	var token := {"id": 1, "x": 0.0, "y": 0.0, "size": 1.0, "rotation_deg": 0.0, "color": "#ff0000"}
	var layout := {"version": 1, "tiles": [], "map_tokens": [token]}
	map.files["test_layout.json"] = JSON.stringify(layout)
	map._reload_layout()
	_expect(map.errors.is_empty() and map.map_tokens.size() == 1, "Jelző betöltése")
	_expect(map.map_tokens_root.visible, "Alapértelmezésben látható")

	var terrain := MeshInstance3D.new()
	var box := BoxMesh.new()
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = Color.GREEN
	box.material = material
	terrain.mesh = box
	terrain.position.y = 1.0
	map.add_child(terrain)
	if DisplayServer.get_name() != "headless":
		await RenderingServer.frame_post_draw
		var shown := _centre_pixel()
		_expect(shown.r > shown.g, "A jelző takarja a magasabb terepet")

	map.files["settings.json"] = '{"map_tokens_3d":false}'
	map._poll_settings()
	_expect(not map.map_tokens_root.visible, "Kapcsoló ki")
	if DisplayServer.get_name() != "headless":
		await RenderingServer.frame_post_draw
		var hidden := _centre_pixel()
		_expect(hidden.g > hidden.r, "Kikapcsolva a terep marad látható")
	map.files["settings.json"] = '{"map_tokens_3d":true}'
	map._poll_settings()
	_expect(map.map_tokens_root.visible and map.map_tokens.size() == 1, "Kapcsoló vissza")

	token.x = 2.0
	map.files["test_layout.json"] = JSON.stringify(layout)
	map._reload_layout()
	_expect(is_equal_approx(map.map_tokens[1.0].node.position.x, 2.0), "Mozgatott jelző")
	layout.erase("map_tokens")
	map.files["test_layout.json"] = JSON.stringify(layout)
	map._reload_layout()
	_expect(map.map_tokens_root.get_child_count() == 0 and map.errors.is_empty(), "Régi layout vagy eltűnt jelző")
	if not failed:
		print("Map tokens: OK")
	quit(1 if failed else 0)


func _centre_pixel() -> Color:
	var image := root.get_texture().get_image()
	return image.get_pixelv(image.get_size() / 2)
