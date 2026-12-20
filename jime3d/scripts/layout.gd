class_name Layout
extends RefCounted
## A Python adapter (narrator/map_export.py) elrendezésfájljának beolvasása és sémaellenőrzése.

const VERSION := 1


static func _num(v) -> bool:
	return (typeof(v) == TYPE_FLOAT or typeof(v) == TYPE_INT) and is_finite(float(v))


## -> {"tiles": Array[Dictionary], "errors": PackedStringArray, "raw": Dictionary}
static func parse(body: String, path: String) -> Dictionary:
	var out := {"tiles": [], "map_tokens": [], "errors": PackedStringArray(), "raw": {}}
	if body.is_empty() and not FileAccess.file_exists(path):
		out.errors.append("nincs elrendezésfájl: %s" % path)
		return out
	var data = JSON.parse_string(body)
	if typeof(data) != TYPE_DICTIONARY:
		out.errors.append("hibás JSON: %s" % path)
		return out
	out.raw = data
	if int(data.get("version", -1)) != VERSION:
		out.errors.append("ismeretlen verzió: %s" % str(data.get("version")))
		return out
	var tiles = data.get("tiles")
	if typeof(tiles) != TYPE_ARRAY:
		out.errors.append("a 'tiles' nem lista")
		return out
	var seen := {}
	for i in tiles.size():
		var t = tiles[i]
		var err := validate_tile(t)
		if err != "":
			out.errors.append("tiles[%d]: %s" % [i, err])
			continue
		if seen.has(t.id):
			out.errors.append("tiles[%d]: ismétlődő id %s" % [i, str(t.id)])
			continue
		seen[t.id] = true
		out.tiles.append(t)
	var tokens = data.get("map_tokens", [])
	if typeof(tokens) != TYPE_ARRAY:
		out.errors.append("a 'map_tokens' nem lista")
		return out
	seen.clear()
	for i in tokens.size():
		var t = tokens[i]
		if not _valid_token(t) or seen.has(t.id):
			out.errors.append("map_tokens[%d]: érvénytelen vagy ismétlődő jelző" % i)
			continue
		seen[t.id] = true
		out.map_tokens.append(t)
	return out


## "" ha rendben, különben a hiba szövege. Érvénytelen lap nem kerül a térképre.
static func validate_tile(t) -> String:
	if typeof(t) != TYPE_DICTIONARY:
		return "nem objektum"
	if typeof(t.get("code")) != TYPE_STRING or t.code == "":
		return "hiányzó lapazonosító"
	for key in ["x", "y", "rotation_deg"]:
		if not _num(t.get(key)):
			return "%s: érvénytelen %s (%s)" % [t.code, key, str(t.get(key))]
	var hexes = t.get("hexes")
	if typeof(hexes) != TYPE_ARRAY:
		return "%s: hiányzó hexes" % t.code
	for h in hexes:
		if typeof(h) != TYPE_ARRAY or h.size() < 2 or not _num(h[0]) or not _num(h[1]):
			return "%s: érvénytelen hatszög" % t.code
	var spaces = t.get("spaces", [])
	if typeof(spaces) != TYPE_ARRAY:
		return "%s: érvénytelen spaces" % t.code
	for s in spaces:
		if typeof(s) != TYPE_ARRAY or s.size() != 2 or not _num(s[0]) or not _num(s[1]):
			return "%s: érvénytelen mezőpont" % t.code
	var uv = t.get("uv")
	if uv != null:
		var a = uv.get("a")
		var off = uv.get("t")
		if typeof(a) != TYPE_ARRAY or a.size() != 2 or typeof(off) != TYPE_ARRAY or off.size() != 2:
			return "%s: érvénytelen uv" % t.code
		var det := float(a[0][0]) * float(a[1][1]) - float(a[0][1]) * float(a[1][0])
		if absf(det) < 1e-12:
			return "%s: elfajult uv-transzformáció" % t.code
	return ""


## Változásérzékeléshez: ha ez nem változik, a lap csomópontja érintetlen marad.
static func signature(t: Dictionary) -> String:
	return JSON.stringify([t.code, t.get("texture"), t.x, t.y, t.rotation_deg, t.hexes, t.get("spaces", []), t.get("uv")])


static func _valid_token(t) -> bool:
	if typeof(t) != TYPE_DICTIONARY:
		return false
	for key in ["id", "x", "y", "size", "rotation_deg"]:
		if not _num(t.get(key)):
			return false
	return t.size > 0.0
