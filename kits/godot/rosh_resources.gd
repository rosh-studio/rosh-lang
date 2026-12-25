class_name RoshResources
extends RefCounted

## Every resource play() changed: held so the cache keeps the changed copy.
static var _held: Dictionary = {}
## The Rosh layer for a game whose things are data, not nodes (cards, relics, settings).
## Each adopted thing is a Godot Resource, or one inside it, found by a path, so a thing
## with no name of its own (a card's second ability) still gets a stable Rosh name:
##
##   const WHERE := {"big_gain": {"resource": "res://cards/tier0/card_big.tres", "path": ["abilities", 0]}}
##   var problems := RoshResources.play(ADOPTED, WHERE, save_text)   # [] : applied
##
## Resources are cached by path, so every load() of that file in the game gets the changed
## one: a change made at startup holds wherever the game reads the value. Godot frees a
## resource nothing refers to, and the next load() reads the file again, so play() keeps the
## resources it changed (found by rosh_check.gd, 12 Dec). Checked by
## tests/resources_play.gd. Draft (P-067, 12 Dec 2026).


## The object a thing names, or null.
static func target(where: Dictionary, thing: String) -> Object:
	if not where.has(thing) or not ResourceLoader.exists(where[thing]["resource"]):
		return null
	var at: Variant = load(where[thing]["resource"])
	for step in where[thing].get("path", []):
		if at is Object and step is String and step in at:
			at = at.get(step)
		elif at is Array and (step is int or step is float) and int(step) >= 0 and int(step) < at.size():
			at = at[int(step)]
		else:
			return null
	return at if at is Object else null


## Each adopted thing's declared properties as they are now: for RoshSave.make, before and after.
static func current(adopted: Dictionary, where: Dictionary) -> Dictionary:
	var room := {}
	for thing in adopted["things"]:
		var o := target(where, thing)
		if o == null:
			continue
		room[thing] = {}
		for prop in adopted["things"][thing]:
			if prop in o:
				room[thing][prop] = o.get(prop)
	return room


## Apply a save to the game's resources. All or nothing: every target is found and every
## value checked before anything is set. Returns [] when applied, else the problems.
static func play(adopted: Dictionary, where: Dictionary, save_text: String) -> Array:
	var result := RoshSave.load_save(RoshSave.spec(), adopted, JSON.parse_string(save_text))
	if result.has("refused"):
		return result["refused"]
	# Load each file once and keep it while planning, so a card freed between targets can't
	# take a change with it.
	var tops := {}
	for thing in where:
		var path = where[thing].get("resource")
		if path is String and ResourceLoader.exists(path):
			tops[path] = load(path)
	var problems := {}
	var plan: Array = []
	for s in result["set"]:
		var o := target(where, s[0])
		if o == null:
			problems["not_found " + s[0]] = true
		elif not (s[1] in o):
			problems["not_found %s.%s" % [s[0], s[1]]] = true
		else:
			var value = s[2]
			# JSON numbers arrive as floats; an int property must get a whole number.
			if typeof(o.get(s[1])) == TYPE_INT:
				if not (value is float or value is int) or float(value) != floorf(float(value)):
					problems["wrong_type %s.%s" % [s[0], s[1]]] = true
					continue
				value = int(value)
			plan.append([o, s[1], value])
	if not problems.is_empty():
		var listed: Array = problems.keys()
		listed.sort()
		return listed
	for p in plan:
		(p[0] as Object).set(p[1], p[2])
	_held.merge(tops, true)
	return []
