class_name RoshSave
extends RefCounted
## A game amended through Rosh, played back with no console, no server and no English.
## Port of rosh-lang/src/rosh_lang/core/save.py over the same save.json, checked by
## save.cases.json (tests/save_cases.gd). Draft (P-067, 12 Dec 2026).
##
##   var problems := RoshSave.play(world, adopted, FileAccess.get_file_as_string("res://amended.json"))
##   # [] : the adopted nodes now look as saved.  Otherwise nothing changed, and why.
##
## All or nothing: a save with any problem changes nothing. Nothing in a save runs.


## load(spec, adopted, save) -> {"set": [[thing, property, value], ...]} or {"refused": [...]}
static func load_save(spec: Dictionary, adopted, save) -> Dictionary:
	if not _adopted_ok(spec, adopted):
		return {"refused": ["bad_adopted"]}
	if not (save is Dictionary) or save.get("format") != spec["format"] \
			or not (save.get("game") is String) or not _is_version(spec, save.get("game_version")) \
			or not (save.get("things") is Dictionary) \
			or (save.has("record") and not (save["record"] is Array)):
		return {"refused": ["not_a_save"]}
	if save["game"] != adopted["game"]:
		return {"refused": ["wrong_game"]}
	if save["game_version"] > adopted["version"]:
		return {"refused": ["newer_game"]}
	var rules: Dictionary = spec["core"].duplicate()
	rules.merge(adopted.get("properties", {}))
	var problems := {}
	var sets: Array = []
	for thing in save["things"]:
		var values = save["things"][thing]
		if not adopted["things"].has(thing):
			problems["not_adopted " + thing] = true
			continue
		if not (values is Dictionary):
			problems["not_a_save " + thing] = true
			continue
		for prop in values:
			if not (prop in adopted["things"][thing]):
				problems["not_allowed %s.%s" % [thing, prop]] = true
				continue
			var wrong := _check(rules[prop], values[prop])
			if wrong != "":
				problems["%s %s.%s" % [wrong, thing, prop]] = true
			else:
				sets.append([thing, prop, values[prop]])
	if not problems.is_empty():
		var listed: Array = problems.keys()
		listed.sort()
		return {"refused": listed}
	sets.sort_custom(func(a, b): return a[0] < b[0] if a[0] != b[0] else a[1] < b[1])
	return {"set": sets}


## A save from a room: {"save": {...}, "left_out": [...]}. `shipped` is each adopted thing's
## record as the game placed it, `current` the room now. Only declared properties that differ,
## with values load_save accepts, go in; whatever else changed is named in left_out.
static func make(spec: Dictionary, adopted: Dictionary, shipped: Dictionary,
		current: Dictionary, record = null) -> Dictionary:
	var rules: Dictionary = spec["core"].duplicate()
	rules.merge(adopted.get("properties", {}))
	var left := {}
	var things := {}
	for thing in current:
		if not adopted["things"].has(thing):
			left["not_adopted " + thing] = true
			continue
		var before: Dictionary = shipped.get(thing, {})
		var now: Dictionary = current[thing]
		for prop in now:
			var value = now[prop]
			if before.has(prop) and _same(before[prop], value):
				continue
			if not (prop in adopted["things"][thing]):
				left["not_allowed %s.%s" % [thing, prop]] = true
				continue
			var wrong := _check(rules[prop], value)
			if wrong != "":
				left["%s %s.%s" % [wrong, thing, prop]] = true
				continue
			if not things.has(thing):
				things[thing] = {}
			things[thing][prop] = value
		for prop in before:
			if not now.has(prop):
				left["removed %s.%s" % [thing, prop]] = true
	for thing in shipped:
		if not current.has(thing):
			left["removed " + thing] = true
	var save := {"format": spec["format"], "game": adopted["game"], "game_version": adopted["version"], "things": things}
	if record is Array:
		save["record"] = record
	elif record != null:
		left["not_a_save record"] = true
	var listed: Array = left.keys()
	listed.sort()
	return {"save": save, "left_out": listed}


static func _same(a, b) -> bool:
	if _is_number(a) and _is_number(b):
		return float(a) == float(b)
	return typeof(a) == typeof(b) and a == b


## The spec shipped beside this script (a copy of rosh_lang/core/save.json).
static func spec() -> Dictionary:
	var here: String = (RoshSave as Script).resource_path.get_base_dir()
	return JSON.parse_string(FileAccess.get_file_as_string(here.path_join("save.json")))


## Apply a save to a world's adopted nodes: each starts as the game placed it, then takes the
## saved values. Returns [] when applied, else the problems (and nothing changed).
## `world` is a RoshWorld, typed as Node so this file compiles in a game that ships only the
## resource adapter (found on Worlds Upon The Wind, 12 Dec).
static func play(world: Node, adopted: Dictionary, save_text: String) -> Array:
	var save = JSON.parse_string(save_text)
	var result := load_save(spec(), adopted, save)
	if result.has("refused"):
		return result["refused"]
	var room := {}
	for n in adopted["things"]:
		if world._adopted.has(n):
			var node: Node3D = world._adopted[n]
			# As the game shipped it, taken once: a second load starts from the same place.
			if not node.has_meta("rosh_shipped"):
				node.set_meta("rosh_shipped", baseline(node))
			room[n] = (node.get_meta("rosh_shipped") as Dictionary).duplicate(true)
	for s in result["set"]:
		if room.has(s[0]):
			room[s[0]][s[1]] = s[2]
	world.replace_all(room)
	return []


## A node's record as the game shipped it: where it stands and its own starting properties.
static func baseline(node: Node3D) -> Dictionary:
	var p := node.global_position
	var r := {"x": p.x, "z": p.z}
	if absf(p.y) > 0.01:
		r["y"] = p.y
	if absf(node.rotation_degrees.y) > 0.01:
		r["turn"] = node.rotation_degrees.y
	# A node the game ships hidden stays hidden unless a save shows it (found by rosh_check, 13 Dec).
	if not node.visible:
		r["visible"] = "no"
	r.merge(node.get_meta("rosh", {}))
	return r


static func _is_number(v) -> bool:
	return (v is float or v is int) and is_finite(float(v))


static func _is_version(spec: Dictionary, v) -> bool:
	return _is_number(v) and float(v) == floorf(float(v)) and v >= 0 and v <= spec["version_max"]


const RULE_KEYS := {"number": ["max", "min", "type"], "text": ["max_length", "type"], "yesno": ["type"]}


static func _rule_ok(rule) -> bool:
	if not (rule is Dictionary) or not (rule.get("type") is String) or not RULE_KEYS.has(rule["type"]):
		return false
	var keys: Array = rule.keys()
	keys.sort()
	if keys != RULE_KEYS[rule["type"]]:
		return false
	match rule["type"]:
		"number":
			return _is_number(rule["min"]) and _is_number(rule["max"]) and rule["min"] <= rule["max"]
		"text":
			var n = rule["max_length"]
			return _is_number(n) and float(n) == floorf(float(n)) and n >= 0 and n <= 10000
	return true


static func _adopted_ok(spec: Dictionary, a) -> bool:
	if not (a is Dictionary) or a.get("format") != spec["adopted_format"]:
		return false
	if not (a.get("game") is String) or not _is_version(spec, a.get("version")):
		return false
	var own = a.get("properties", {})
	if not (a.get("things") is Dictionary) or not (own is Dictionary):
		return false
	for name in own:
		if spec["core"].has(name) or not _rule_ok(own[name]):
			return false
	for props in a["things"].values():
		if not (props is Array):
			return false
		for p in props:
			if not (p is String) or (not spec["core"].has(p) and not own.has(p)):
				return false
	return true


static func _check(rule: Dictionary, value) -> String:
	match rule["type"]:
		"number":
			if not _is_number(value):
				return "wrong_type"
			return "" if value >= rule["min"] and value <= rule["max"] else "out_of_bounds"
		"yesno":
			return "" if value is String and value in ["yes", "no"] else "wrong_type"
	if not (value is String):
		return "wrong_type"
	if value.length() > int(rule["max_length"]):
		return "out_of_bounds"
	if rule.has("pattern"):
		for p in rule["pattern"]:
			if RegEx.create_from_string("^(?:" + p + ")$").search(value):
				return ""
		return "out_of_bounds"
	return ""
