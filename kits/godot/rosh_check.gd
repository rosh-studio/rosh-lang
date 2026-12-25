extends SceneTree
## rosh-check: does a roshified Godot game meet level 1 of the standard (P-067)?
## Level 1 ("Play"): a save changes the game, all or nothing, within its bounds; a bad save
## changes nothing. The agent that roshified the game runs this and hands over the output.
##
##   godot --headless --path <game> -s res://addons/rosh/rosh_check.gd -- <kit.json> [<save.json>]
##
## kit.json (paths are res:// or absolute):
##   {"adopted": {...rosh.adopted/1...},
##    "resources": {"big_gain": {"resource": "res://cards/card_big.tres", "path": ["abilities", 0]}},
##    "show": {"big_gain": "get_ability_name"}}      # optional: the game's own text, before/after
## Without a save, it makes one: the first number property of the first thing, moved inside
## its bounds. Prints one line per check and ROSH CHECK LEVEL 1 PASS or FAIL; exit 0 on pass.
##
## Node-kind games (things the game placed in a scene) use a scene and node paths instead:
##   {"adopted": {...}, "scene": "res://levels/island.tscn", "nodes": {"hut": "Village/Hut"}}
## The scene is instantiated, a RoshWorld adopts the nodes, and the same checks run on what
## the nodes become: position, turn, scale, visibility and mesh colours.

var fails := 0
var kit: Dictionary
var adopted: Dictionary
var where: Dictionary


func _init() -> void:
	process_frame.connect(_run, CONNECT_ONE_SHOT)


func _run() -> void:
	var args := OS.get_cmdline_user_args()
	if args.is_empty():
		print("usage: godot --headless --path <game> -s res://addons/rosh/rosh_check.gd -- <kit.json> [<save.json>]")
		return quit(2)
	var parsed = JSON.parse_string(_read(args[0]))
	if not (parsed is Dictionary and parsed.get("adopted") is Dictionary \
			and (parsed.get("resources") is Dictionary or parsed.get("nodes") is Dictionary)):
		print("FAIL kit: %s needs \"adopted\", and \"resources\" or \"scene\" + \"nodes\"" % args[0])
		return quit(1)
	kit = parsed
	adopted = kit["adopted"]
	var spec := RoshSave.spec()
	if kit.has("nodes"):
		return _run_nodes(spec)
	where = kit["resources"]

	# 1. The adopted list is one the standard accepts.
	var empty := {"format": "rosh.save/1", "game": adopted.get("game"), "game_version": adopted.get("version"), "things": {}}
	var r := RoshSave.load_save(spec, adopted, empty)
	_check(r.has("set"), "adopted list accepted", str(r.get("refused", "")))
	if r.has("refused"):
		return _end()

	# 2. Every adopted thing is in the game, with every adopted property, of the declared type.
	var shipped := RoshResources.current(adopted, where)
	for thing in adopted["things"]:
		var o := RoshResources.target(where, thing)
		_check(o != null, "found %s" % thing, str(where.get(thing, "no entry in resources")))
		if o == null:
			continue
		for prop in adopted["things"][thing]:
			var rule: Dictionary = _rule(spec, prop)
			if not (prop in o):
				_check(false, "found %s.%s" % [thing, prop], "the object has no such property")
				continue
			var v = o.get(prop)
			var ok: bool = (rule["type"] == "number" and (v is int or v is float)) \
				or (rule["type"] == "text" and (v is String or v is StringName)) \
				or (rule["type"] == "yesno" and v is bool)
			_check(ok, "%s.%s is %s" % [thing, prop, rule["type"]], "it is %s" % type_string(typeof(v)))
			if ok and rule["type"] == "number":
				_check(float(v) >= float(rule["min"]) and float(v) <= float(rule["max"]),
					"%s.%s as shipped (%s) is inside its bounds" % [thing, prop, v], "bounds %s..%s" % [rule["min"], rule["max"]])
	if fails:
		return _end()

	var before := _shown()
	# 3. Bad saves are refused and change nothing.
	for bad in _bad_saves(spec, shipped):
		var problems := RoshResources.play(adopted, where, JSON.stringify(bad[1]))
		var same := RoshResources.current(adopted, where) == shipped
		_check(not problems.is_empty() and same, "refused: %s" % bad[0], "problems %s, unchanged %s" % [problems, same])

	# 4. A good save applies, reads back exactly, and the game shows it.
	var save = JSON.parse_string(_read(args[1])) if args.size() > 1 else _good_save(spec, shipped)
	if save == null:
		_check(false, "a save to apply", "none given and no number property to make one from")
		return _end()
	var problems := RoshResources.play(adopted, where, JSON.stringify(save))
	_check(problems.is_empty(), "save applied", str(problems))
	if problems.is_empty():
		var now := RoshResources.current(adopted, where)
		for thing in save["things"]:
			for prop in save["things"][thing]:
				var want = save["things"][thing][prop]
				var got = now[thing][prop]
				_check((got is int or got is float) and float(got) == float(want) or got == want,
					"%s.%s reads back %s" % [thing, prop, want], "got %s" % got)
		var after := _shown()
		for thing in kit.get("show", {}):
			print("     shown %s: %s  ->  %s" % [thing, before[thing], after[thing]])
			if before[thing] == null or after[thing] == null:
				_check(false, "the game's own text for %s can be shown" % thing,
					"%s is missing or needs arguments" % kit["show"][thing])
			elif save["things"].has(thing):
				_check(before[thing] != after[thing], "the game's own text for %s changed" % thing, "it did not")
	_end()


func _end() -> void:
	print("ROSH CHECK LEVEL 1 %s (%d failed)" % ["PASS" if fails == 0 else "FAIL", fails])
	quit(0 if fails == 0 else 1)


func _check(ok: bool, what: String, why: String) -> void:
	print(("  ok   " if ok else "  FAIL ") + what + ("" if ok else "  [" + why + "]"))
	if not ok:
		fails += 1


func _read(path: String) -> String:
	return FileAccess.get_file_as_string(path)


func _rule(spec: Dictionary, prop: String) -> Dictionary:
	if spec["core"].has(prop):
		return spec["core"][prop]
	return adopted.get("properties", {}).get(prop, {"type": "?"})


func _shown() -> Dictionary:
	var out := {}
	for thing in kit.get("show", {}):
		var o := RoshResources.target(where, thing)
		var method: String = kit["show"][thing]
		if o == null or not o.has_method(method) or _required_args(o, method) > 0:
			out[thing] = null     # can't be shown: counted as a failure below
		else:
			var v = o.call(method)
			out[thing] = null if v == null else str(v)
	return out


func _required_args(o: Object, method: String) -> int:
	for m in o.get_method_list():
		if m["name"] == method:
			return m["args"].size() - m["default_args"].size()
	return 0


func _first_number(spec: Dictionary) -> Array:
	for thing in adopted["things"]:
		for prop in adopted["things"][thing]:
			if _rule(spec, prop)["type"] == "number":
				return [thing, prop]
	return []


func _save(things: Dictionary, game = null, version = null) -> Dictionary:
	return {"format": "rosh.save/1", "game": adopted["game"] if game == null else game,
		"game_version": adopted["version"] if version == null else version, "things": things}


func _good_save(spec: Dictionary, shipped: Dictionary):
	var at := _first_number(spec)
	if at.is_empty():
		return null
	var rule := _rule(spec, at[1])
	var v: float = float(shipped[at[0]][at[1]])
	var to: float = v + 1 if v + 1 <= float(rule["max"]) else v - 1
	return _save({at[0]: {at[1]: to}})


func _bad_saves(spec: Dictionary, shipped: Dictionary) -> Array:
	# Each carries a good change (when there is one to make), so an adapter that applies
	# before it decides is caught.
	var good_save = _good_save(spec, shipped)
	var change: Dictionary = good_save["things"] if good_save != null else {}
	var with_thing := change.duplicate(true)
	with_thing["not_adopted_thing"] = {"x": 1}
	var not_save := {"format": "something else", "things": change.duplicate(true)}
	var out := [
		["another game's save", _save(change.duplicate(true), str(adopted["game"]) + "-other")],
		["a save from a newer version", _save(change.duplicate(true), null, int(adopted["version"]) + 1)],
		["a thing that isn't adopted", _save(with_thing)],
		["not a save at all", not_save],
	]
	var at := _first_number(spec)
	if not at.is_empty():
		var rule := _rule(spec, at[1])
		var good: Dictionary = _good_save(spec, shipped)
		var ok_part: Dictionary = good["things"]
		# Each pairs a good change with a bad one: the good one must not get through either.
		out.append(["a value over the maximum", _save(_merge(ok_part, at, float(rule["max"]) + 1))])
		out.append(["a value under the minimum", _save(_merge(ok_part, at, float(rule["min"]) - 1))])
		out.append(["text where a number goes", _save(_merge(ok_part, at, "ten"))])
		var unadopted := ok_part.duplicate(true)
		unadopted[at[0]]["not_an_adopted_property"] = 1
		out.append(["a property that isn't adopted", _save(unadopted)])
	return out


func _merge(base: Dictionary, at: Array, value) -> Dictionary:
	# The good change, plus a bad value for the same property on the next adopted thing
	# with it (or the same thing when there is no other).
	var things := base.duplicate(true)
	for thing in adopted["things"]:
		if thing != at[0] and at[1] in adopted["things"][thing]:
			things[thing] = {at[1]: value}
			return things
	things[at[0]] = {at[1]: value}
	return things


# ---------------------------------------------------------------- node-kind games

## What RoshWorld sets on a node the game placed. Other properties reach the node only through
## its own _rosh_changed(record) method.
const NODE_SETS := ["x", "y", "z", "turn", "size", "color", "visible", "label"]
var world: Node
var nodes := {}


func _run_nodes(spec: Dictionary) -> void:
	var packed = load(str(kit.get("scene", ""))) if ResourceLoader.exists(str(kit.get("scene", ""))) else null
	_check(packed is PackedScene, "scene loads", str(kit.get("scene", "no scene in the kit")))
	if not (packed is PackedScene):
		return _end()
	var scene: Node = packed.instantiate()
	root.add_child(scene)
	world = RoshWorld.new()
	world.show_labels = false
	root.add_child(world)

	var r := RoshSave.load_save(spec, adopted, {"format": "rosh.save/1", "game": adopted.get("game"),
		"game_version": adopted.get("version"), "things": {}})
	_check(r.has("set"), "adopted list accepted", str(r.get("refused", "")))
	if r.has("refused"):
		return _end()
	var any := false
	for thing in adopted["things"]:
		any = any or not adopted["things"][thing].is_empty()
	_check(any, "something is adopted", "no thing has any property")
	for thing in adopted["things"]:
		var path: String = str(kit["nodes"].get(thing, ""))
		var node = scene.get_node_or_null(path) if path != "" else null
		_check(node is Node3D, "found %s" % thing, "no Node3D at %s" % (path if path != "" else "(no path in nodes)"))
		if not (node is Node3D):
			continue
		nodes[thing] = node
		world.adopt(node, thing)
		for prop in adopted["things"][thing]:
			_check(prop in NODE_SETS or node.has_method("_rosh_changed"), "%s.%s is set by the node adapter" % [thing, prop],
				"a save would accept it and nothing would change (no _rosh_changed on the node)")
			if prop == "color":
				_check(not _colours(node).is_empty(), "%s has a mesh to paint" % thing, "no MeshInstance3D under it")
	if fails:
		return _end()

	var shipped := _node_snapshot()
	var change := _node_change()
	var gt: String = change[0]
	var gp: String = change[1]
	var gv = change[2]
	for bad in _node_bad_saves(spec, gt, gp, gv):
		var problems := RoshSave.play(world, adopted, bad[1])
		var same := _node_snapshot() == shipped
		_check(not problems.is_empty() and same, "refused: %s" % bad[0], "problems %s, unchanged %s" % [problems, same])

	var problems := RoshSave.play(world, adopted, _save_text({gt: {gp: gv}}))
	_check(problems.is_empty(), "save applied (%s.%s = %s)" % [gt, gp, gv], str(problems))
	if problems.is_empty():
		var now := _node_snapshot()
		var why := _node_read_back(now[gt], shipped[gt], gp, gv)
		_check(why == "", "%s.%s reads back %s" % [gt, gp, gv], why)
		var field: String = {"x": "p", "y": "p", "z": "p", "turn": "r", "size": "s", "visible": "v", "color": "c", "label": ""}[gp] \
			if gp in NODE_SETS else ""
		var changed := []
		for t in now:
			for f in now[t]:
				if (t != gt or f != field) and now[t][f] != shipped[t][f]:
					changed.append("%s.%s" % [t, f])
		_check(changed.is_empty(), "nothing else changed", "changed: %s" % [changed])
	_check(RoshSave.play(world, adopted, _save_text({})).is_empty() and _node_snapshot() == shipped,
		"an empty save gives the game back as shipped", "changed: %s" % [_diff(_node_snapshot(), shipped)])
	_end()


func _save_text(things: Dictionary, game = null, version = null) -> String:
	return JSON.stringify(_save(things, game, version))


func _colours(node: Node) -> Array:
	var out := []
	var meshes: Array = node.find_children("*", "MeshInstance3D", true, false)
	if node is MeshInstance3D:
		meshes.push_front(node)
	for m in meshes:
		var mat = m.material_override if m.material_override else m.get_active_material(0)
		out.append(mat.albedo_color.to_html() if mat is BaseMaterial3D else "")
	return out


func _node_snapshot() -> Dictionary:
	var out := {}
	for t in nodes:
		var n: Node3D = nodes[t]
		out[t] = {"p": n.global_position.snapped(Vector3.ONE * 1e-4), "r": n.rotation_degrees.snapped(Vector3.ONE * 1e-3),
			"s": n.scale.snapped(Vector3.ONE * 1e-4), "v": n.visible, "c": _colours(n)}
	return out


func _diff(a: Dictionary, b: Dictionary) -> Array:
	var out := []
	for t in a:
		for f in a[t]:
			if a[t][f] != b[t][f]:
				out.append("%s.%s %s -> %s" % [t, f, b[t][f], a[t][f]])
	return out


func _node_change() -> Array:
	for t in adopted["things"]:
		for p in adopted["things"][t]:
			if not (p in NODE_SETS) or not nodes.has(t):
				continue
			var n: Node3D = nodes[t]
			match p:
				"color":
					return [t, p, "blue" if _colours(n)[0] == Color.RED.to_html() else "red"]
				"visible":
					return [t, p, "no" if n.visible else "yes"]
				"size":
					return [t, p, 1.5]
				"turn":
					var deg := roundf(n.rotation_degrees.y)
					return [t, p, deg + 90 if deg + 90 <= 36000 else deg - 90]
				"label":
					return [t, p, "rosh check"]
				_:
					var at := roundf(n.global_position["xyz".find(p)])
					return [t, p, at + 1 if at + 1 <= 100000 else at - 1]
	return [adopted["things"].keys()[0], "", null]


func _node_read_back(now: Dictionary, before: Dictionary, p: String, v) -> String:
	match p:
		"color":
			var want: String = (world._material(v) as BaseMaterial3D).albedo_color.to_html()
			return "" if now["c"].all(func(c): return c == want) else "colours %s, want %s" % [now["c"], want]
		"visible":
			return "" if now["v"] == (v == "yes") else "visible %s" % now["v"]
		"size":
			return "" if (now["s"] as Vector3).is_equal_approx((before["s"] as Vector3) * v) else "scale %s" % now["s"]
		"turn":
			return "" if is_equal_approx(now["r"].y, float(v)) else "turn %s" % now["r"].y
		"label":
			return ""
		"x", "y", "z":
			var i := "xyz".find(p)
			return "" if is_equal_approx(now["p"][i], float(v)) else "%s %s" % [p, now["p"][i]]
	return "not checked: %s is the game's own property" % p


func _node_bad_saves(spec: Dictionary, gt: String, gp: String, gv) -> Array:
	var change := {gt: {gp: gv}} if gp != "" else {}
	var out := [
		["another game's save", _save_text(change.duplicate(true), str(adopted["game"]) + "-other")],
		["a save from a newer version", _save_text(change.duplicate(true), null, int(adopted["version"]) + 1)],
		["a thing that isn't adopted", _save_text(_with(change, "not_adopted_thing", "x", 1))],
		["a property that isn't adopted", _save_text(_with(change, gt, "not_an_adopted_property", 1))],
		["not a save at all", JSON.stringify({"format": "something else", "things": change})],
		["not JSON at all", "make the hut bigger"],
	]
	var seen := {}
	for t in adopted["things"]:
		for p in adopted["things"][t]:
			if seen.has(p):
				continue
			seen[p] = true
			var rule := _rule(spec, p)
			match rule["type"]:
				"number":
					out.append(["a value over the maximum (%s)" % p, _save_text(_with(change, t, p, float(rule["max"]) + 1))])
					out.append(["a value under the minimum (%s)" % p, _save_text(_with(change, t, p, float(rule["min"]) - 1))])
					out.append(["text where a number goes (%s)" % p, _save_text(_with(change, t, p, "ten"))])
				"text":
					out.append(["text that is too long (%s)" % p, _save_text(_with(change, t, p, "a".repeat(int(rule["max_length"]) + 1)))])
					if p == "color":
						out.append(["a colour that isn't one (%s)" % p, _save_text(_with(change, t, p, "#zzzzzz"))])
				"yesno":
					out.append(["neither yes nor no (%s)" % p, _save_text(_with(change, t, p, "maybe"))])
	return out


func _with(change: Dictionary, thing: String, prop: String, value) -> Dictionary:
	var out := change.duplicate(true)
	if not out.has(thing):
		out[thing] = {}
	out[thing][prop] = value
	return out
