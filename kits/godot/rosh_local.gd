class_name RoshLocal
extends RoshClient
## A Rosh room kept in the game itself: no server. It speaks the same signals as
## RoshClient, so a RoshWorld and a RoshConsole bound to it work unchanged.
##
## The object statements: `create object m`, `destroy m`, `set m.x to <value>`,
## `set n to <value>`, `say …`, `print "n is {n}"`, `look`, `look m`, `get m`, `forget m.x`,
## `action knock on m as "Knock"`, `block action knock on m`, `carry key`. Values: numbers, "text",
## bare words (kept as text, as the server does), `nothing`, `object m`, other
## properties and variables, with + - * / (+ joins when either side is text).
## Checked against the core cases (rosh-lang/conformance/cases.json) for these
## statements: rosh-godot/tests/core_cases.gd. Blocks (if, repeat, when, define),
## lists and events are not here yet (P-061 step 2).
##
## As the definition says: a line that can't be read stops the whole change before
## anything runs; a line refused while running stops there, and earlier lines stay.

const SHAPES := ["cube", "sphere", "cylinder", "cone", "torus", "plane"]
const MAX_TEXT := 100000
const MAX_VALUES := 64  # in one expression (THE-LANGUAGE.md)
const DEFAULTS := ["x", "z", "size"]  # what `create object` gives a thing
# From rosh_lang/core/actions.json: each action's group, the reserved words, the custom name
# rule. run_cases.py checks this line matches it, and local.mjs's copy.
const ACTIONS := {"actions":{"look":"play","take":"play","open":"play","answer":"play","use":"play","go":"play","hint":"play","move":"build","colour":"build","remove":"build"},"reserved":["action","add","after","animate","answer","background","block","carry","click","clear","connect","create","define","delete","destroy","do","drop","else","end","event","export","for","forget","get","give","go","help","hide","hint","if","inventory","lock","look","make","move","on","open","play","print","remove","repeat","reset","say","send","set","show","sound","sprite","take","undo","unlock","use","when"],"custom_name_pattern":"^[a-z][a-z_]{0,23}$"}
const NOBODY_TO_CARRY := "There is no one to carry for outside a shared room."

## name -> record, the room as it stands.
var objects := {}
## variables: name -> value
var vars := {}
## "holder.prop" -> name of the object it points at (`set lamp.parent to object table`)
var refs := {}
## The room's own facts: room.custom_knock, room.action_take.
var room_facts := {}
var _open := false

# A name: a letter or _, then letters, digits, _ or -, 64 at most (THE-LANGUAGE.md, Decided 5).
var _name_rx := RegEx.create_from_string("^[A-Za-z_][A-Za-z0-9_-]{0,63}$")
var _set_rx := RegEx.create_from_string("^(?i)set\\s+([A-Za-z_][A-Za-z0-9_-]*)(?:\\.([A-Za-z_][A-Za-z0-9_-]*))?\\s+to(?:\\s+(.*))?$")
var _action_rx := RegEx.create_from_string("(?is)^(\\S+)(?:\\s+on\\s+(.+?))?(?:\\s+as\\s+(.*))?$")
var _forget_rx := RegEx.create_from_string("^(.*\\S)\\.([A-Za-z_][\\w-]*)$")
var _carry_rx := RegEx.create_from_string("^[A-Za-z_][A-Za-z0-9_]*$")
var _custom_rx := RegEx.create_from_string(ACTIONS["custom_name_pattern"])
var _tok_rx := RegEx.create_from_string(
	"\\s*(?:(\"(?:[^\"\\\\]|\\\\.)*\")|((?:\\d+\\.?\\d*|\\.\\d+)(?:[eE][+-]?\\d+)?)|([A-Za-z_][A-Za-z0-9_]*(?:-[A-Za-z0-9_]+)*(?:\\.[A-Za-z_][A-Za-z0-9_-]*)?)|([-+*/]))")


## Open the room: run its starting code, then tell whoever is listening, as a server would.
func start(code := "") -> Dictionary:
	user_id = "local"
	world_id = "local"
	var result := run(code)
	_open = true
	connected.emit(user_id, {"objects": objects.duplicate(true)})
	return result


## Open a saved room line by line: a line that's refused is reported and the rest still
## loads, as a room's own code does. Returns what was refused.
func start_saved(code: String) -> PackedStringArray:
	user_id = "local"
	world_id = "local"
	var problems := PackedStringArray()
	var number := 0
	for raw in code.split("\n"):
		number += 1
		var r := run(raw)
		if not r.ok:
			problems.append("line %d: %s" % [number, r.error.trim_prefix("line 1: ")])
	_open = true
	connected.emit(user_id, {"objects": objects.duplicate(true)})
	return problems


## Carry on from a room as it stood (a server that went away): same things, kept here now.
func start_from(room: Dictionary) -> void:
	objects = room.duplicate(true)
	start("")


func is_open() -> bool:
	return _open


func join(_ws_url: String) -> Error:
	return ERR_UNAVAILABLE


func send_rosh(command: String, _from_rule := "") -> String:
	_next_id += 1
	# Answered on the next frame, after the caller carries on, as a socket's reply would be.
	_run_and_tell.call_deferred(command)
	return "local-%d" % _next_id


func _process(_delta: float) -> void:
	pass


func _run_and_tell(command: String) -> void:
	var result := run_live(command)
	if not result.ok:
		rejected.emit(result.error, true)
		return
	changed.emit(result.created, result.updated, result.deleted, command, true)
	for words in result.said:
		said.emit(words, true)
	for words in result.notes:
		note.emit(words)


## Run a command as a live room does: all of it, or (refused) none of it, as the
## language says (THE-LANGUAGE.md, Decided 4). The result adds what changed:
## "created" and "updated" (full records) and "deleted" (names).
func run_live(command: String) -> Dictionary:
	var before := objects.duplicate(true)
	var kept := [vars.duplicate(true), refs.duplicate(true), room_facts.duplicate(true)]
	var result := run(command)
	result["created"] = {}
	result["updated"] = {}
	result["deleted"] = []
	if not result.ok:
		objects = before
		vars = kept[0]
		refs = kept[1]
		room_facts = kept[2]
		result.said = []
		result.notes = []
		return result
	for n in objects:
		if not before.has(n):
			result.created[n] = objects[n].duplicate()
		elif before[n] != objects[n]:
			result.updated[n] = objects[n].duplicate()
	for n in before:
		if not objects.has(n):
			result.deleted.append(n)
	return result


## Run Rosh. {"ok": bool, "error": text, "said": [...], "notes": [...]}.
func run(code: String) -> Dictionary:
	var result := {"ok": true, "error": "", "said": [], "notes": []}
	var statements: Array = []
	var number := 0
	for raw in code.split("\n"):
		number += 1
		var line := raw.replace("\t", " ").strip_edges()
		if line == "" or line.begins_with("#"):
			continue
		var s := _parse(line)
		if s.has("error"):
			return _fail(result, "line %d: %s" % [number, s.error])
		s["line"] = number
		statements.append(s)
	for s in statements:
		var problem := _exec(s, result)
		if problem != "":
			return _fail(result, "line %d: %s" % [s.line, problem])
	return result


func _fail(result: Dictionary, why: String) -> Dictionary:
	result.ok = false
	result.error = why
	return result


## The room as Rosh: what makes it again, on a server or on the next run.
func room_code() -> String:
	var lines := PackedStringArray()
	for n in objects:
		lines.append("create object " + n)
	for n in objects:
		# `create object` gives x, z and size; one erased, or made text since, is undone first.
		for key in DEFAULTS:
			var had = objects[n].get(key)
			if not (had is float or had is int):
				lines.append("set %s.%s to nothing" % [n, key])
		for key in objects[n]:
			var v = objects[n][key]
			if refs.has(n + "." + key):
				lines.append("set %s.%s to object %s" % [n, key, v])
			else:
				lines.append("set %s.%s to %s" % [n, key, _written(v)])
	for key in room_facts:
		if refs.has("room." + key):
			lines.append("set room.%s to object %s" % [key, room_facts[key]])
		else:
			lines.append("set room.%s to %s" % [key, _written(room_facts[key])])
	for v in vars:
		lines.append("set %s to %s" % [v, _written(vars[v])])
	return "\n".join(lines)


# ---- Reading a line ----------------------------------------------------------

func _parse(line: String) -> Dictionary:
	var word := line.get_slice(" ", 0).to_lower()
	match word:
		"create":
			var parts := line.split(" ", false)
			if parts.size() != 3 or parts[1].to_lower() != "object":
				return {"error": "write it as: create object <name>"}
			if not _name_rx.search(parts[2]):
				return {"error": "'%s' isn't a name: a letter or _, then letters, digits, _ or -, 64 at most" % parts[2]}
			return {"op": "create", "name": parts[2]}
		"destroy":
			var parts := line.split(" ", false)
			if parts.size() != 2:
				return {"error": "write it as: destroy <name>"}
			return {"op": "destroy", "name": parts[1]}
		"set":
			var m := _set_rx.search(line)
			if not m:
				return {"error": "write it as: set <thing>.<property> to <value>"}
			if m.get_string(3).strip_edges() == "":
				return {"error": "nothing follows 'to'"}
			for part in [m.get_string(1), m.get_string(2)]:
				if part != "" and not _name_rx.search(part):
					return {"error": "'%s' isn't a name: a letter or _, then letters, digits, _ or -, 64 at most" % part}
			var expr := _tokens(m.get_string(3).strip_edges())
			if expr.has("error"):
				return expr
			return {"op": "set", "name": m.get_string(1), "prop": m.get_string(2), "expr": expr.tokens}
		"say":
			var words := line.substr(3).strip_edges()
			if words.begins_with("\"") and words.ends_with("\"") and words.length() >= 2:
				words = words.substr(1, words.length() - 2)
			if words == "":
				return {"error": "say what?"}
			return {"op": "say", "words": words}
		"print":
			var expr := _tokens(line.substr(5).strip_edges())
			if expr.has("error"):
				return expr
			if expr.tokens.is_empty():
				return {"error": "print what?"}
			return {"op": "print", "expr": expr.tokens}
		"look", "get":
			var parts := line.split(" ", false)
			return {"op": "look", "name": parts[parts.size() - 1] if parts.size() > 1 else ""}
		"forget":
			var m := _forget_rx.search(line.substr(6).strip_edges())
			if not m:
				return {"error": "forget needs a thing and one property, like: forget torc.color"}
			return {"op": "forget", "name": "_".join(m.get_string(1).split(" ", false)), "prop": m.get_string(2)}
		"carry":
			if not _carry_rx.search(line.substr(5).strip_edges()):
				return {"error": "carry requires one thing's name"}
			return {"op": "carry"}
		"action":
			return _parse_action(line.substr(6).strip_edges())
		"block":
			return _parse_block(line.substr(5).strip_edges())
	return {"error": "Unknown keyword: '%s'" % line.get_slice(" ", 0)}


## action knock on cabinet as "Knock": set cabinet.custom_knock to "Knock" (rosh_lang parser.py).
func _parse_action(rest: String) -> Dictionary:
	var parts := _action_rx.search(rest) if rest != "" else null
	if not parts:
		return {"error": "action what? Write: action knock on cabinet as \"Knock\""}
	var verb := parts.get_string(1).to_lower()
	var where := (" on %s" % parts.get_string(2)) if parts.get_start(2) >= 0 else ""
	var fact := _action_fact(verb, "action")
	if fact.has("error"):
		return fact
	if parts.get_start(3) < 0:
		return {"error": "action %s%s as what? Give its button's label: action %s%s as \"%s\"" % [verb, where, verb, where, verb[0].to_upper() + verb.substr(1)]}
	var label := parts.get_string(3).strip_edges()
	var text := label
	if label.length() >= 2 and label[0] == label[label.length() - 1] and label[0] in "\"'":
		text = label.substr(1, label.length() - 2)
	else:
		label = "\"%s\"" % label
	if text.strip_edges() == "":
		return {"error": "An empty label turns the action off. Write that as: block action %s%s" % [verb, where]}
	if label[0] == "\"" and "\"" in label.substr(1, label.length() - 2):
		return {"error": "A label can't hold a double quote; use single quotes around it"}
	return _action_set(parts, fact.fact, text)


func _parse_block(rest: String) -> Dictionary:
	var words := rest.split(" ", false)
	if words.is_empty() or words[0].to_lower() != "action" or words.size() < 2:
		return {"error": "block what? Write: block action knock on wall, or block action take"}
	var parts := _action_rx.search(rest.substr(rest.find(words[0]) + words[0].length()).strip_edges())
	if not parts:
		return {"error": "block action what? Write: block action knock on wall"}
	var verb := parts.get_string(1).to_lower()
	if parts.get_start(3) >= 0:
		return {"error": "block action %s takes no label: it turns the action off" % verb}
	var fact := _action_fact(verb, "block action")
	if fact.has("error"):
		return fact
	return _action_set(parts, fact.fact, "")


## The fact a verb names, action_<standard play action> or custom_<own>, or why it can't be one.
func _action_fact(verb: String, keyword: String) -> Dictionary:
	var actions: Dictionary = ACTIONS["actions"]
	if actions.has(verb):
		if actions[verb] == "build":
			return {"error": "'%s' is a build action, which a room can't turn on or off one at a time. To turn all of them off: set room.build_actions to false" % verb}
		return {"fact": "action_" + verb}
	for name in actions:
		if name.length() >= 4 and _one_slip(verb, name):
			return {"error": "'%s' isn't an action. Did you mean '%s'?" % [verb, name]}
	if verb in ACTIONS["reserved"]:
		return {"error": "'%s' is a Rosh word, so it can't name an action: '%s cabinet' would run as Rosh. Choose another word" % [verb, verb]}
	if not _custom_rx.search(verb):
		return {"error": "'%s' can't name an action: use one lowercase word, letters and _ only, up to 24 (like: %s knock)" % [verb, keyword]}
	return {"fact": "custom_" + verb}


## One letter added, dropped, changed, or two side by side swapped.
static func _one_slip(a: String, b: String) -> bool:
	if a == b or absi(a.length() - b.length()) > 1:
		return false
	if a.length() == b.length():
		var diff: Array = []
		for i in a.length():
			if a[i] != b[i]:
				diff.append(i)
		return diff.size() == 1 or (diff.size() == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
	var short := a if a.length() < b.length() else b
	var long := b if a.length() < b.length() else a
	for i in long.length():
		if long.substr(0, i) + long.substr(i + 1) == short:
			return true
	return false


## The set an action line means: on a thing (its words joined by _), or the room's own.
func _action_set(parts: RegExMatch, fact: String, text: String) -> Dictionary:
	var owner := "_".join(parts.get_string(2).strip_edges().split(" ", false)) if parts.get_start(2) >= 0 else "room"
	if not _name_rx.search(owner):
		return {"error": "'%s' isn't a name: a letter or _, then letters, digits, _ or -, 64 at most" % owner}
	return {"op": "set", "name": owner, "prop": fact, "value": text}


func _tokens(text: String) -> Dictionary:
	var out: Array = []
	var at := 0
	while at < text.length():
		var m := _tok_rx.search(text, at)
		if not m or m.get_start() != at:
			return {"error": "can't read '%s'" % text.substr(at).strip_edges()}
		if m.get_string(1) != "":
			var words := _unescape(m.get_string(1))
			if words.length() > MAX_TEXT:
				return {"error": "that text is too long"}
			out.append({"text": words})
		elif m.get_string(2) != "":
			var n := m.get_string(2).to_float()
			if is_inf(n) or is_nan(n):
				return {"error": "that number is too big"}
			out.append({"num": n})
		elif m.get_string(3) != "":
			out.append({"word": m.get_string(3)})
		else:
			out.append({"op": m.get_string(4)})
		at = m.get_end()
		while at < text.length() and text[at] == " ":
			at += 1
	if out.filter(func(t): return not t.has("op")).size() > MAX_VALUES:
		return {"error": "more than %d values in one line" % MAX_VALUES}
	return {"tokens": out}


func _unescape(quoted: String) -> String:
	var inner := quoted.substr(1, quoted.length() - 2)
	return inner.replace("\\\"", "\"").replace("\\\\", "\\")


# ---- Running a line ------------------------------------------------------------

func _exec(s: Dictionary, result: Dictionary) -> String:
	match s.op:
		"create":
			if objects.has(s.name):
				return "'%s' already exists, so creating it again would wipe it. To change it, use set." % s.name
			if vars.has(s.name):
				return "'%s' is already a value's name" % s.name
			var spot := _free_spot()
			objects[s.name] = {"x": spot.x, "z": spot.y, "size": 1.0}
		"destroy":
			if not objects.has(s.name):
				return "'%s' isn't here" % s.name
			var holder := _pointed_at_by(s.name)
			if holder != "":
				return "%s points at %s: change that first" % [holder, s.name]
			_forget(s.name)
		"say":
			result.said.append(s.words)
		"print":
			var expr: Array = []
			for tok in s.expr:
				if tok.has("text"):
					var filled = _interpolate(tok.text)
					if _is_error(filled):
						return filled.error
					expr.append({"text": filled})
				else:
					expr.append(tok)
			var value = _eval(expr)
			if _is_error(value):
				return value.error
			result.said.append(_plain(value))
		"look":
			if s.name == "":
				result.notes.append("Here: " + (", ".join(PackedStringArray(objects.keys())) if not objects.is_empty() else "nothing yet"))
			elif objects.has(s.name):
				var r: Dictionary = objects[s.name]
				result.notes.append(str(r.get("label", s.name)) + (": " + str(r["description"]) if r.has("description") else ""))
			else:
				return "'%s' isn't here" % s.name
		"set":
			var value = s.value if s.has("value") else _eval(s.expr)
			if _is_error(value):
				return value.error
			return _assign(s.name, s.prop, value)
		"forget":
			var record = _holder(s.name)
			if record == null:
				return "forget %s.%s: there's no object '%s'." % [s.name, s.prop, s.name]
			record.erase(s.prop)
			refs.erase(s.name + "." + s.prop)
		"carry":
			result.said.append(NOBODY_TO_CARRY)  # as rosh-lang does with no shared room
	return ""


func _assign(target: String, prop: String, value) -> String:
	var is_ref: bool = value is Dictionary and value.has("ref")
	if prop != "":
		if vars.has(target):
			return "%s is a value, not a thing, so it has no %s" % [target, prop]
		var holder = _holder(target)
		if holder == null:
			return "'%s' isn't here" % target
		var record: Dictionary = holder
		var key := target + "." + prop
		if value == null:
			record.erase(prop)
			refs.erase(key)
			return ""
		var was = record.get(prop)
		if was != null and _kind(was, refs.has(key)) != _kind(value, is_ref):
			return "%s is %s, so it can't become %s" % [key, _kind(was, refs.has(key)), _kind(value, is_ref)]
		if is_ref:
			record[prop] = value.ref
			refs[key] = value.ref
			return ""
		var problem := _check_drawable(target, prop, value)
		if problem != "":
			return problem
		record[prop] = value
		return ""
	# A variable, or an object set to nothing (forgotten).
	if objects.has(target):
		if value != null:
			return "'%s' is a thing: set one of its properties" % target
		var holder := _pointed_at_by(target)
		if holder != "":
			return "%s points at %s: change that first" % [holder, target]
		_forget(target)
		return ""
	if value == null:
		vars.erase(target)
		return ""
	var old = vars.get(target)
	if old != null and _kind(old, old is Dictionary) != _kind(value, is_ref):
		return "%s is %s, so it can't become %s" % [target, _kind(old, old is Dictionary), _kind(value, is_ref)]
	vars[target] = value
	return ""


func _check_drawable(target: String, prop: String, value) -> String:
	if prop == "shape" and not (str(value).to_lower() in SHAPES):
		return "%s.shape '%s' isn't a shape Rosh can draw, so nothing changed. Try cube, sphere, cylinder, cone, torus or plane." % [target, _plain(value)]
	if prop == "color" and value is String:
		var w: String = value.to_lower().replace(" ", "")
		var known := RoshColors.TABLE.has(w) or (w.begins_with("#") and Color.html_is_valid(w))
		for shade in RoshColors.SHADES:
			if w.begins_with(shade) and RoshColors.TABLE.has(w.substr(shade.length())):
				known = true
		if not known:
			return "%s.color '%s' isn't a colour Rosh can draw, so nothing changed." % [target, value]
	return ""


# ---- Values ----------------------------------------------------------------------
# An error travels as {"error": why}; a reference is {"ref": name}; anything else is a value.

func _eval(tokens: Array):
	var pos := [0]
	var v = _sum(tokens, pos)
	if _is_error(v):
		return v
	if pos[0] != tokens.size():
		return _err("put text with spaces in quotes: \"like this\"")
	return v


func _sum(t: Array, pos: Array):
	var left = _term(t, pos)
	while not _is_error(left) and pos[0] < t.size() and t[pos[0]].get("op", "") in ["+", "-"]:
		var op: String = t[pos[0]].op
		pos[0] += 1
		var right = _term(t, pos)
		if _is_error(right):
			return right
		left = _apply(op, left, right)
	return left


func _term(t: Array, pos: Array):
	var left = _unary(t, pos)
	while not _is_error(left) and pos[0] < t.size() and t[pos[0]].get("op", "") in ["*", "/"]:
		var op: String = t[pos[0]].op
		pos[0] += 1
		var right = _unary(t, pos)
		if _is_error(right):
			return right
		left = _apply(op, left, right)
	return left


func _unary(t: Array, pos: Array):
	if pos[0] < t.size() and t[pos[0]].get("op", "") in ["+", "-"]:
		var negative: bool = t[pos[0]].op == "-"
		pos[0] += 1
		var v = _unary(t, pos)
		if _is_error(v):
			return v
		if not (v is float or v is int):
			return _err("a sign goes before a number")
		return -v if negative else v
	return _atom(t, pos)


func _atom(t: Array, pos: Array):
	if pos[0] >= t.size():
		return _err("something is missing at the end")
	var tok: Dictionary = t[pos[0]]
	pos[0] += 1
	if tok.has("num"):
		return float(tok.num)
	if tok.has("text"):
		return tok.text
	if tok.has("op"):
		return _err("'%s' needs a value before it" % tok.op)
	var w: String = tok.word
	if w == "nothing":
		return null
	if w == "object":
		if pos[0] >= t.size() or not t[pos[0]].has("word"):
			return _err("object needs a name")
		var target: String = t[pos[0]].word
		pos[0] += 1
		if not objects.has(target):
			return _err("there's no object called %s" % target)
		return {"ref": target}
	if "." in w:
		var thing := w.get_slice(".", 0)
		var prop := w.get_slice(".", 1)
		var record = _holder(thing)
		if record == null:
			return _err("'%s' isn't here" % thing)
		if not record.has(prop):
			return _err("%s has no %s yet" % [thing, prop])
		return record[prop]
	if vars.has(w):
		return vars[w]
	if "-" in w and not objects.has(w.get_slice(".", 0)):
		for part in w.get_slice(".", 0).split("-"):
			if vars.has(part) or objects.has(part) or part.is_valid_float():
				return _err("'%s': write a minus with spaces round it (%s)" % [w, " - ".join(w.split("-"))])
	return w  # a bare word is text, as the server keeps it


## "n is {n}": each {name} or {thing.prop} replaced by its value; a name that isn't there is refused.
func _interpolate(text: String):
	var rx := RegEx.create_from_string("\\{([A-Za-z_][A-Za-z0-9_-]*(?:\\.[A-Za-z_][A-Za-z0-9_-]*)?)\\}")
	var out := ""
	var at := 0
	for m in rx.search_all(text):
		out += text.substr(at, m.get_start() - at)
		var word := m.get_string(1)
		if not ("." in word or vars.has(word) or objects.has(word)):
			return _err("{%s}: there's no %s here" % [word, word])
		var v = _atom([{"word": word}], [0])
		if _is_error(v):
			return v
		out += _plain(v)
		at = m.get_end()
	return out + text.substr(at)


func _apply(op: String, a, b):
	var a_num: bool = a is float or a is int
	var b_num: bool = b is float or b is int
	if op == "+" and (a is String or b is String) and (a_num or a is String) and (b_num or b is String):
		var joined: String = _plain(a) + _plain(b)
		if joined.length() > MAX_TEXT:
			return _err("that text is too long")
		return joined
	if not (a_num and b_num):
		return _err("%s works on numbers" % {"+": "adding", "-": "taking away", "*": "multiplying", "/": "dividing"}[op])
	var v: float
	match op:
		"+":
			v = a + b
		"-":
			v = a - b
		"*":
			v = a * b
		"/":
			if b == 0:
				return _err("dividing by 0 has no answer")
			v = a / b
	if is_inf(v) or is_nan(v):
		return _err("that number is too big")
	return v


func _is_error(v) -> bool:
	return v is Dictionary and v.has("error")


static func _err(why: String) -> Dictionary:
	return {"error": why}


static func _plain(v) -> String:
	return RoshRules.fmt(v) if (v is float or v is int) else str(v)


## A value as Rosh that reads back exactly: numbers at full precision (fmt rounds to two
## places, for people; a saved room mustn't).
static func _written(v) -> String:
	if v is float or v is int:
		var f := float(v)
		if f == floorf(f) and absf(f) < 1e15:
			return str(int(f))
		return String.num_scientific(f)
	if v is Dictionary and v.has("ref"):
		return "object " + str(v.ref)
	return "\"%s\"" % str(v).replace("\\", "\\\\").replace("\"", "\\\"")


static func _kind(v, is_ref: bool) -> String:
	if is_ref:
		return "a reference"
	return "a number" if (v is float or v is int) else "text"


## The record a dotted name reads and writes: a thing's, or the room's own (`room.custom_knock`)
## when no thing is called room. null if neither.
func _holder(name: String):
	if objects.has(name):
		return objects[name]
	return room_facts if name == "room" and not vars.has(name) else null


func _pointed_at_by(target: String) -> String:
	for key in refs:
		if refs[key] == target:
			return key
	for v in vars:
		if vars[v] is Dictionary and vars[v].get("ref") == target:
			return v
	return ""


func _forget(n: String) -> void:
	objects.erase(n)
	for key in refs.keys():
		if key.begins_with(n + "."):
			refs.erase(key)


func _free_spot() -> Vector2:
	# Round the middle, a step apart, first free place: where a new thing stands.
	for r in range(0, 12):
		for dz in range(-r, r + 1):
			for dx in range(-r, r + 1):
				if maxi(absi(dx), absi(dz)) != r:
					continue
				var taken := false
				for n in objects:
					var o: Dictionary = objects[n]
					if absf(float(o.get("x", 0)) - dx) < 0.5 and absf(float(o.get("z", 0)) - dz) < 0.5:
						taken = true
						break
				if not taken:
					return Vector2(dx, dz)
	return Vector2(randi_range(-12, 12), randi_range(-12, 12))
