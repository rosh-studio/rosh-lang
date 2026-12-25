class_name RoshRules
extends RefCounted
## Plain English to Rosh, read from the language's rules (english.rules.json, a copy of
## rosh-lang/english/rules.json: tools/rules.py keeps it in step). The GDScript engine:
## the same as engine.py and engine.mjs, line for line, and cases.json checks all three.
## Needs no server: this is what lets a game understand people offline.
##
##   var rules := RoshRules.load_files("res://addons/rosh/english.rules.json", ["res://game/rules.json"])
##   rules.translate("make the hut red", world.objects)
##   -> {"rosh": ["set hut.color to red"], "rule": "make-thing-colour"}

const MAX_TAKE := {"thing": 3, "colour": 2, "count": 2}

var words := {}
var skip := {}
var rosh_first := {}
var rules: Array = []

var _slot_rx := RegEx.create_from_string("^\\{(?:(\\w+):)?(\\w+)\\}$")
var _tok_rx := RegEx.create_from_string("[^\\s,]+")
var _tok_brace_rx := RegEx.create_from_string("\\{[\\w:]+\\}|[^\\s,]+")
var _word_rx := RegEx.create_from_string("^[a-z][a-z0-9_-]*$")
var _num_rx := RegEx.create_from_string("^-?\\d+(\\.\\d+)?$")
var _int_rx := RegEx.create_from_string("^\\d+$")
var _tpl_rx := RegEx.create_from_string("\\{(\\w+)(?:\\.(\\d))?\\}")


## The language's rules, then a game's own (tried first).
static func load_files(path: String, extra_paths: Array = []) -> RoshRules:
	var data = JSON.parse_string(FileAccess.get_file_as_string(path))
	var extra: Array = []
	for p in extra_paths:
		var d = JSON.parse_string(FileAccess.get_file_as_string(p))
		if typeof(d) == TYPE_DICTIONARY:
			extra += d.get("rules", [])
	return RoshRules.new(data if typeof(data) == TYPE_DICTIONARY else {}, extra)


func _init(data: Dictionary = {}, extra: Array = []) -> void:
	if data.is_empty():
		return
	words = data["words"]
	for s in data["skip"]:
		skip[s] = true
	for s in data["rosh_first"]:
		rosh_first[s] = true
	for r in extra + data["rules"]:
		rules.append(_compile(r))


func is_loaded() -> bool:
	return not rules.is_empty()


## {"rosh": [lines], "rule": id}; {"rosh": [text], "rule": "rosh"} for a line that's
## already Rosh; or {"refuse": why} when no rule fits.
func translate(text: String, objects: Dictionary) -> Dictionary:
	var said := text.strip_edges().split(" ", false)
	if said.is_empty():
		return {"refuse": "Nothing to do."}
	if rosh_first.has(said[0].to_lower()):
		return {"rosh": [text.strip_edges()], "rule": "rosh"}  # valid Rosh is never read as English
	var tokens := _tokens(text, false)
	for rule in rules:
		var slots = _match(rule["parts"], tokens, 0, {}, objects)
		if slots != null:
			return {"rosh": _fill(rule, slots, objects), "rule": rule["id"]}
	return {"refuse": "No rule for \"%s\"." % text.strip_edges()}


func _compile(rule: Dictionary) -> Dictionary:
	var parts: Array = []
	for tok in _tokens(rule["say"], true):
		var m := _slot_rx.search(tok)
		if m:
			var named := m.get_string(1)
			parts.append(["slot", named if named != "" else m.get_string(2), m.get_string(2)])
		else:
			parts.append(["word", tok])
	var compiled := rule.duplicate()
	compiled["parts"] = parts
	return compiled


func _tokens(text: String, keep_braces: bool) -> Array:
	text = text.to_lower().strip_edges()
	while text.length() > 0 and text.right(1) in [".", "!", "?"]:
		text = text.left(-1)
	var out: Array = []
	for m in (_tok_brace_rx if keep_braces else _tok_rx).search_all(text):
		var t: String = m.get_string()
		if not skip.has(t):
			out.append(t)
	return out


# ---- matching ---------------------------------------------------------------

func _match(parts: Array, tokens: Array, i: int, slots: Dictionary, objects: Dictionary):
	if parts.is_empty():
		return slots if i == tokens.size() else null
	var part: Array = parts[0]
	var rest := parts.slice(1)
	if part[0] == "word":
		if i < tokens.size() and tokens[i] == part[1]:
			return _match(rest, tokens, i + 1, slots, objects)
		return null
	var slot_name: String = part[1]
	var kind: String = part[2]
	for take in range(1, int(MAX_TAKE.get(kind, 1)) + 1):
		if i + take > tokens.size():
			break
		var said := tokens.slice(i, i + take)
		var value = _read(kind, said, objects)
		if value != null:
			var next := slots.duplicate()
			next[slot_name] = [value, " ".join(PackedStringArray(said))]
			var found = _match(rest, tokens, i + take, next, objects)
			if found != null:
				return found
	return null


func _read(kind: String, said: Array, objects: Dictionary):
	var parts := PackedStringArray(said)
	var joined := " ".join(parts)
	if kind == "thing":
		for candidate in ["_".join(parts), "-".join(parts), "".join(parts)]:
			if objects.has(candidate):
				return candidate
		for thing in objects:
			var record = objects[thing]
			if typeof(record) == TYPE_DICTIONARY and \
					str(record.get("label", "")).trim_prefix('"').trim_suffix('"').to_lower() == joined:
				return thing
		return null
	if kind == "new" or kind == "word":
		return said[0] if said.size() == 1 and _word_rx.search(said[0]) else null
	if kind == "number":
		return joined.to_float() if said.size() == 1 and _num_rx.search(joined) else null
	if kind == "count":
		if _int_rx.search(joined) and joined.to_int() >= 1 and joined.to_int() <= 50:
			return joined.to_int()
		return words["count"].get(joined)
	if kind == "colour":
		if said.size() == 1 and said[0] in words["colour"]:
			return said[0]
		if said.size() == 2 and said[0] in words["shade"] and said[1] in words["colour"]:
			return said[0] + said[1]
		return null
	if words.has(kind) and typeof(words[kind]) == TYPE_DICTIONARY:
		return words[kind].get(joined)
	return null


# ---- filling ----------------------------------------------------------------

func _fill(rule: Dictionary, slots: Dictionary, objects: Dictionary) -> Array:
	var taken := {}
	for k in objects:
		taken[k] = true
	var lines: Array = []
	var times: int = int(slots[rule["each"]][0]) if rule.has("each") else 1
	var lets: Dictionary = rule.get("let", {})
	for _n in times:
		var values := {}
		for k in slots:
			values[k] = slots[k][0]
		for key in lets:
			values[key] = _eval(lets[key], slots, objects, taken)
		for template in rule["means"]:
			lines.append(_fill_template(template, values))
	return lines


func _fill_template(template: String, values: Dictionary) -> String:
	var out := ""
	var at := 0
	for m in _tpl_rx.search_all(template):
		out += template.substr(at, m.get_start() - at)
		var v = values[m.get_string(1)]
		if m.get_string(2) != "":
			v = v[m.get_string(2).to_int()]
		out += fmt(v)
		at = m.get_end()
	return out + template.substr(at)


func _eval(expr, slots: Dictionary, objects: Dictionary, taken: Dictionary):
	if typeof(expr) != TYPE_ARRAY:
		return expr
	var op: String = expr[0]
	var args: Array = expr.slice(1)
	if op == "slot":
		var v = slots[args[0]][0]
		return v[int(args[1])] if args.size() > 1 else v
	if op == "said":
		return str(slots[args[0]][1]).replace(" ", "_")
	var ev: Array = []
	for a in args:
		ev.append(_eval(a, slots, objects, taken))
	match op:
		"prop":
			var record = objects.get(slots[args[0]][0])
			var v = record.get(ev[1]) if typeof(record) == TYPE_DICTIONARY else null
			if typeof(v) == TYPE_INT or typeof(v) == TYPE_FLOAT:
				return float(v)
			var text := str(v if v != null else "").strip_edges().trim_prefix('"').trim_suffix('"')
			return text.to_float() if _num_rx.search(text) else ev[2]
		"add":
			return ev[0] + ev[1]
		"mul":
			return ev[0] * ev[1]
		"singular":
			return singular(ev[0])
		"fresh":
			var n := 0
			while taken.has(ev[0] if n == 0 else "%s-%d" % [ev[0], n]):
				n += 1
			var fresh_name: String = ev[0] if n == 0 else "%s-%d" % [ev[0], n]
			taken[fresh_name] = true
			return fresh_name
	push_error("RoshRules: unknown op " + op)
	return null


## A number as Rosh writes it: at most two places, no trailing zeros.
static func fmt(v) -> String:
	if typeof(v) != TYPE_INT and typeof(v) != TYPE_FLOAT:
		return str(v)
	var s := "%.2f" % (floor(float(v) * 100.0 + 0.5) / 100.0)
	s = s.rstrip("0").rstrip(".")
	return "0" if s == "-0" or s == "" else s


static func singular(word: String) -> String:
	for end in ["ches", "shes", "sses", "xes"]:
		if word.ends_with(end):
			return word.left(-2)
	if word.ends_with("s") and not word.ends_with("ss") and word.length() > 2:
		return word.left(-1)
	return word
