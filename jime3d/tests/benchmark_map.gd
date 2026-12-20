extends SceneTree
## Godot --path jime3d --disable-vsync --rendering-method mobile --script res://tests/benchmark_map.gd -- --follow --quality=balanced --show-fps
## Magas minőséghez: --rendering-method forward_plus és --quality=high.

func _initialize() -> void:
	call_deferred("_measure")


func _measure() -> void:
	var map := preload("res://main.tscn").instantiate()
	root.add_child(map)
	if map.get_script() == null or not map.errors.is_empty() or (map.tiles.is_empty() and not map.battle.active()):
		push_error("A méréshez betöltött térkép szükséges.")
		quit(1)
		return
	# Bemelegítés után a tényleges képkockák közötti időt mérjük, nem a szimuláció időlépését.
	var start := Time.get_ticks_usec()
	while Time.get_ticks_usec() - start < 2000000:
		await RenderingServer.frame_post_draw
	var times := PackedInt64Array()
	start = Time.get_ticks_usec()
	var last := start
	while last - start < 5000000:
		await RenderingServer.frame_post_draw
		var now := Time.get_ticks_usec()
		times.append(now - last)
		last = now
	times.sort()
	print("%s %s %s: %.1f FPS, p95 %.2f ms" % [map.quality_override, RenderingServer.get_current_rendering_method(),
		root.size, times.size() * 1000000.0 / (last - start), times[floori(times.size() * 0.95)] / 1000.0])
	quit()
