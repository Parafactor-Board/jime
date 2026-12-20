extends Control
## Képernyő-overlay. Játéknézetben csak hibát / túlcsordulást / rövid értesítést mutat;
## kalibrációban talajrácsot, mezőközéppontokat (2D vetület = kereszt, 3D felszín = kör) és a vetület adatait.

var main: Node3D
var font: Font


func _ready() -> void:
	font = ThemeDB.fallback_font


func _text(pos: Vector2, s: String, col := Color(0.92, 0.88, 0.78), size := 15) -> void:
	for o in [Vector2(-1, -1), Vector2(1, -1), Vector2(-1, 1), Vector2(1, 1)]:
		draw_string(font, pos + o, s, HORIZONTAL_ALIGNMENT_LEFT, -1, size, Color.BLACK)
	draw_string(font, pos, s, HORIZONTAL_ALIGNMENT_LEFT, -1, size, col)


func _draw() -> void:
	if main == null or main.camera == null:
		return
	if main.show_fps or (main.follow and main.settings.get("map_fps_3d", false)):
		var fps := "%d FPS" % Engine.get_frames_per_second()
		var width := font.get_string_size(fps, HORIZONTAL_ALIGNMENT_LEFT, -1, 15).x
		_text(Vector2(size.x - width - 14, 24), fps)
	var y := 24.0
	if not main.errors.is_empty():
		for e in main.errors:
			_text(Vector2(14, y), tr("HIBA: ") + e, Color(1, 0.45, 0.4))
			y += 20
	for a in main.alerts:
		_text(Vector2(14, y), a, Color(1, 0.75, 0.35))
		y += 20
	if not main.overflow.is_empty():
		_text(Vector2(14, y), tr("TÚLCSORDULÁS – kilóg a rögzített képből: %s  (a kamera nem mozdul; F2 kalibráció)") % ", ".join(main.overflow), Color(1, 0.35, 0.3), 17)
		y += 22
	var saved = main.calib.get("screen_size")
	if saved is Array and saved.size() == 2 and Vector2(saved[0], saved[1]) != get_viewport_rect().size \
			and ((not main.battle.active() and not main.follow) or main.calibrating):
		_text(Vector2(14, y), tr("A kalibráció %d × %d px-hez készült, most %d × %d px – a mezők pixelhelye eltér (F2, Enter)")
			% [int(saved[0]), int(saved[1]), int(get_viewport_rect().size.x), int(get_viewport_rect().size.y)],
			Color(1, 0.8, 0.3))
		y += 20
	if main.notice_left > 0.0:
		_text(Vector2(14, y), main.notice, Color(1, 0.85, 0.4))
		y += 20
	if not main.animate and not main.calibrating:
		_text(Vector2(14, size.y - 14), tr("animáció szünetel (P)"), Color(0.8, 0.75, 0.6), 13)
	if main.calibrating:
		_draw_calibration(y)


func _ground_hit(screen: Vector2) -> Vector3:
	var cam: Camera3D = main.camera
	var o := cam.project_ray_origin(screen)
	var n := cam.project_ray_normal(screen)
	return o - n * (o.y / n.y) if absf(n.y) > 1e-6 else o


## settings.json "monitor": a célmonitor fizikai szélessége és felbontása -> centiméteres lépték.
func _physical_line(view_w: float, px_per_unit: float) -> String:
	var m = main.settings.get("monitor")
	if not (m is Dictionary) or not m.has("width_cm") or not m.has("resolution"):
		return ""
	var cm_per_px: float = float(m.width_cm) / float(m.resolution[0])
	var unit_cm := px_per_unit * cm_per_px
	var note := "" if is_equal_approx(view_w, float(m.resolution[0])) else \
		tr("  (csak teljes képernyőn, a %d px széles célmonitoron érvényes)") % int(m.resolution[0])
	return tr("célmonitor %.0f cm: 1 egység = %.2f cm, hatszögtávolság %.1f cm%s") % [
		float(m.width_cm), unit_cm, 1.7648 * unit_cm, note]


func _draw_calibration(y0: float) -> void:
	var cam: Camera3D = main.camera
	var rect := get_viewport_rect()
	# talajrács (világegység), minden 5. vonal erősebb
	var lo := Vector2(INF, INF)
	var hi := Vector2(-INF, -INF)
	for s in [Vector2.ZERO, Vector2(rect.size.x, 0), Vector2(0, rect.size.y), rect.size]:
		var g := _ground_hit(s)
		lo = lo.min(Vector2(g.x, -g.z))
		hi = hi.max(Vector2(g.x, -g.z))
	for gx in range(floori(lo.x), ceili(hi.x) + 1):
		var col := Color(1, 1, 1, 0.22 if gx % 5 == 0 else 0.08)
		draw_line(cam.unproject_position(Vector3(gx, 0, -lo.y)), cam.unproject_position(Vector3(gx, 0, -hi.y)), col, 1.0)
	for gy in range(floori(lo.y), ceili(hi.y) + 1):
		var col := Color(1, 1, 1, 0.22 if gy % 5 == 0 else 0.08)
		draw_line(cam.unproject_position(Vector3(lo.x, 0, -gy)), cam.unproject_position(Vector3(hi.x, 0, -gy)), col, 1.0)

	# mezőközéppontok: kereszt = 2D (talajsík) vetület, kör = a 3D felszín ugyanott
	var worst := 0.0
	var lines := []
	for t in main.tiles.values():
		if not t.entry.visible:
			continue
		var node: Node3D = t.node
		for c in t.geo.hexes:
			draw_circle(cam.unproject_position(node.global_transform * Vector3(c.x, 0.0, -c.y)), 2.0,
				Color(1, 1, 1, 0.35))
		var pads: Array = t.pad_heights
		for i in t.geo.pads.size():
			var c: Vector2 = t.geo.pads[i]
			var flat := cam.unproject_position(node.global_transform * Vector3(c.x, 0.0, -c.y))
			var h: float = pads[i] if i < pads.size() else 0.0
			var surf := cam.unproject_position(node.global_transform * Vector3(c.x, h, -c.y))
			worst = maxf(worst, flat.distance_to(surf))
			draw_line(flat - Vector2(9, 0), flat + Vector2(9, 0), Color(1, 0.2, 0.2), 2.0)
			draw_line(flat - Vector2(0, 9), flat + Vector2(0, 9), Color(1, 0.2, 0.2), 2.0)
			draw_arc(surf, 6, 0, TAU, 16, Color(0.3, 1, 0.4), 1.5)
		var mid := cam.unproject_position(node.global_transform * Vector3(t.geo.hexes[0].x, 0.0, -t.geo.hexes[0].y))
		_text(mid + Vector2(12, -12), "%s (%s)" % [t.entry.code, t.mode], Color(1, 0.9, 0.5), 14)
		lines.append(tr("%s  %s  x=%s y=%s rot=%s°  %d figurahely (%s)") % [t.entry.code, t.mode, str(t.entry.x),
			str(t.entry.y), str(t.entry.rotation_deg), t.geo.pads.size(), tr(t.geo.pad_source)])

	var g2s: Array = main._ground_to_screen()
	var px_x := Vector2(g2s[0][0], g2s[1][0]).length()
	var px_y := Vector2(g2s[0][1], g2s[1][1]).length()
	var c = main.calib
	var info := [
		tr("KALIBRÁCIÓ (F2: ki, Enter: mentés, Esc: elvetés)"),
		tr("képernyő: %d × %d px   ablak: %s") % [int(rect.size.x), int(rect.size.y),
			tr("teljes képernyő") if DisplayServer.window_get_mode() == DisplayServer.WINDOW_MODE_FULLSCREEN else tr("ablak")],
		tr("vetület: ortografikus, döntés %.1f°, nézetforgatás %.0f°, méret %.3f egység") % [c.tilt_deg,
			c.view_rotation_deg, c.ortho_size],
		tr("középpont: (%.4f, %.4f)   lépték: %.2f px/egység (x), %.2f px/egység (y)") % [c.center[0], c.center[1], px_x, px_y],
		tr("legnagyobb mezőközép-eltérés a 3D felszín miatt: %.2f px") % worst,
		_physical_line(rect.size.x, px_x),
		tr("nyilak: mozgatás (Shift: finom) · +/-: méret · PgUp/PgDn: döntés · R: 90° · F: illesztés a lapokra"),
	]
	var y := y0 + 6
	for s in info + lines + Array(main.warnings):
		if s == "":
			continue
		_text(Vector2(14, y), s, Color(0.85, 0.95, 1), 14)
		y += 18
