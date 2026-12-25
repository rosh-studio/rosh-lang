class_name RoshWorld
extends Node3D
## Mirrors a Rosh room as 3D nodes, and lets a game's own nodes stand in for the
## room's things. Three ways a thing gets drawn, first match wins:
##
##   1. adopted: a node the game already placed (`adopt(hut)`): Rosh moves, tints,
##      resizes, hides it, and passes every property to its `_rosh_changed(record)`.
##   2. a kind the game knows (`kinds["tree"] = preload("tree.tscn")` or a Callable
##      returning a Node3D): "make a tree" draws the game's own tree.
##   3. otherwise a plain shape (cube, sphere, cylinder, cone, plane, torus).
##
## Every drawn thing is solid (a StaticBody3D), so a bridge said into being can be walked on.

signal thing_changed(name: String, record: Dictionary)
signal thing_removed(name: String)

const PRIMITIVES := ["cube", "box", "block", "sphere", "ball", "cylinder", "cone", "pyramid", "plane", "torus"]
# The room's plain shapes (rosh-portal/placement.py PLAIN_SHAPES): their y is their middle.
const PLAIN_SHAPES := ["cube", "box", "block", "rectangle", "sphere", "ball", "circle", "orb",
		"cylinder", "cone", "pyramid", "torus", "plane", "picture"]
const TRUE_WORDS := ["true", "yes", "on", "1"]

@export var client: RoshClient
@export var show_labels := true

## word -> PackedScene, or Callable returning a Node3D: how this game draws that kind of thing.
var kinds := {}
## name -> record, as the room has it.
var objects := {}

var _things := {}    # name -> {root, body, kind, adopted, base_scale, base_y, label}
var _adopted := {}   # name -> Node3D the game placed itself
var _materials := {}
var _own_looks := {}   # mesh instance id -> its own material_override, before any colour was said


func _ready() -> void:
	if client:
		bind(client)


func _process(_delta: float) -> void:
	_labels_step_aside()


## Nearest first: when two floating labels land on the same piece of screen, the nearer one
## wins and the further one steps aside, as in the browser (rosh-adapter-threejs.js: it gives
## way when a third of it would be buried; a big headline label is drawn but doesn't block).
func _labels_step_aside() -> void:
	var cam := get_viewport().get_camera_3d() if is_inside_tree() else null
	if not cam:
		return
	var view_h := get_viewport().get_visible_rect().size.y
	var px_per_m_at_1 := view_h / (2.0 * tan(deg_to_rad(cam.fov) / 2.0))
	var signs := []
	for n in _things:
		var l: Label3D = _things[n].label
		if l and (_things[n].root as Node3D).visible:
			signs.append([cam.global_position.distance_to(l.global_position), l])
	signs.sort_custom(func(a, b): return a[0] < b[0])
	var claimed := []
	for entry in signs:
		var l: Label3D = entry[1]
		if cam.is_position_behind(l.global_position):
			l.visible = false
			continue
		var centre := cam.unproject_position(l.global_position)
		var size: Vector3 = l.get_aabb().size * (px_per_m_at_1 / maxf(entry[0], 0.1))
		var box := Rect2(centre - Vector2(size.x, size.y) / 2.0, Vector2(size.x, size.y))
		var area := maxf(box.get_area(), 0.0001)
		var worst := 0.0
		for c in claimed:
			worst = maxf(worst, box.intersection(c).get_area() / area)
		l.visible = worst < 1.0 / 3.0
		if l.visible and size.y < 0.22 * view_h:   # (the browser's 0.44 of the screen's -1..1 height)
			claimed.append(box)


## Follow a room: a RoshClient (a server) or a RoshLocal (kept in the game). Binding
## another lets go of the first, so a game can go offline or online mid-play.
func bind(c: RoshClient) -> void:
	if client and client != c:
		unbind(client)
	client = c
	c.connected.connect(_on_connected)
	c.replaced.connect(_on_replaced)
	c.changed.connect(_on_changed)


func unbind(c: RoshClient) -> void:
	for pair in [[c.connected, _on_connected], [c.replaced, _on_replaced], [c.changed, _on_changed]]:
		if pair[0].is_connected(pair[1]):
			pair[0].disconnect(pair[1])


func _on_connected(_id: String, state: Dictionary) -> void:
	replace_all(RoshClient._dict(state.get("objects")))


func _on_replaced(state: Dictionary) -> void:
	replace_all(RoshClient._dict(state.get("objects")))


## Let Rosh drive a node the game placed. Returns the name the room knows it by.
## Put starting properties in its metadata: node.set_meta("rosh", {"lit": "no"}).
func adopt(node: Node3D, as_name := "") -> String:
	var n := as_name if as_name != "" else rosh_name(node.name)
	_adopted[n] = node
	node.set_meta("rosh_base", [node.scale, node.global_position.y])
	return n


## The Rosh lines that tell a new room about the adopted nodes, where the game put them.
func seed_code() -> String:
	var lines := PackedStringArray()
	for n in _adopted:
		var node: Node3D = _adopted[n]
		var p := node.global_position
		lines.append("create object %s" % n)
		lines.append("set %s.x to %s" % [n, _num(p.x)])
		lines.append("set %s.z to %s" % [n, _num(p.z)])
		if absf(p.y) > 0.01:
			lines.append("set %s.y to %s" % [n, _num(p.y)])
		var props: Dictionary = node.get_meta("rosh", {})
		for key in props:
			lines.append("set %s.%s to %s" % [n, key, _value(props[key])])
	return "\n".join(lines)


func thing_node(n: String) -> Node3D:
	return _things[n].root if _things.has(n) else null


## The kind a thing was drawn as ("tree", "cube", "adopted"…), or "".
func kind_of(n: String) -> String:
	return _things[n].kind if _things.has(n) else ""


## The room's name for whatever a ray hit, or "".
func name_of(collider: Object) -> String:
	var node := collider as Node
	while node and node != self:
		if node.has_meta("rosh_name"):
			return node.get_meta("rosh_name")
		node = node.get_parent()
	return ""


func is_shown(record: Dictionary) -> bool:
	return not record.has("visible") or truthy(record["visible"])


## Rosh's yes: "yes", "true", "on", "1" (quoted or not), or a number other than 0.
static func truthy(v) -> bool:
	if typeof(v) in [TYPE_FLOAT, TYPE_INT]:
		return v != 0
	if typeof(v) == TYPE_BOOL:
		return v
	return str(v).strip_edges().trim_prefix('"').trim_suffix('"').to_lower() in TRUE_WORDS


func replace_all(room: Dictionary) -> void:
	for n in objects.keys():
		if not room.has(n):
			_remove(n)
	for n in room:
		_apply(n, RoshClient._dict(room[n]))


func _on_changed(created: Dictionary, updated: Dictionary, deleted: Array, _command: String, _by_me: bool) -> void:
	for n in created:
		_apply(n, RoshClient._dict(created[n]))
	for n in updated:
		_apply(n, RoshClient._dict(updated[n]))
	for n in deleted:
		_remove(str(n))


func _apply(n: String, record: Dictionary) -> void:
	objects[n] = record
	var kind := "adopted" if _adopted.has(n) else _kind_for(n, record)
	if _things.has(n) and _things[n].kind != kind:
		_drop(n)
	if not _things.has(n):
		_things[n] = _make(n, kind)
	_place(_things[n], record)
	thing_changed.emit(n, record)


func _remove(n: String) -> void:
	objects.erase(n)
	_drop(n)
	thing_removed.emit(n)


func _drop(n: String) -> void:
	if not _things.has(n):
		return
	var t: Dictionary = _things[n]
	_things.erase(n)
	if t.adopted:
		# The game's own thing, removed from the room: hidden and not solid, not freed.
		t.root.visible = false
		_set_solid(t.root, false)
	else:
		t.root.queue_free()
	if t.label:
		t.label.queue_free()
	if t.post:
		t.post.queue_free()
	for f in t.faces:
		f.queue_free()


func _kind_for(n: String, record: Dictionary) -> String:
	var shape := str(record.get("shape", "")).strip_edges().trim_prefix('"').trim_suffix('"').to_lower()
	var plain := shape in ["", "cube", "box", "block"]
	# The record first (Roger, 5 Dec, ROGER-DECIDES 67): a shape or a size along an axis says
	# what to draw, so the name is only a guess when the record says nothing about its form.
	# (`stone_1` with `shape cube` or a width is a cube, as the browser draws it.)
	var formless := shape == "" and not (record.has("width") or record.has("height") or record.has("depth"))
	# `kind`: what sort of thing it is, kept by the room ("make a tree called oak").
	var said_kind := str(record.get("kind", "")).strip_edges().trim_prefix('"').trim_suffix('"').to_lower()
	if kinds.has(said_kind):
		return said_kind
	if not plain and kinds.has(shape):
		return shape
	if formless:
		var bare := n.to_lower()
		# Named after a kind: "tree", "tree-2", "tree2", "trees", "old_oak_tree".
		var rx := RegEx.create_from_string("[-_]?\\d+$")
		bare = rx.sub(bare, "")
		for word in [bare] + Array(bare.replace("-", "_").split("_")):
			if kinds.has(word):
				return word
			if word.ends_with("s") and kinds.has(word.trim_suffix("s")):
				return word.trim_suffix("s")
	if shape in PRIMITIVES:
		return shape
	return "cube"


func _make(n: String, kind: String) -> Dictionary:
	var t := {"kind": kind, "adopted": false, "label": null, "body": null, "shape": null, "base_scale": Vector3.ONE, "base_y": 0.0, "post": null, "faces": []}
	if kind == "adopted":
		var node: Node3D = _adopted[n]
		t.root = node
		t.adopted = true
		var base: Array = node.get_meta("rosh_base", [node.scale, node.global_position.y])
		t.base_scale = base[0]
		t.base_y = base[1]
		node.visible = true
		_set_solid(node, true)
	else:
		var root := Node3D.new()
		root.name = n.validate_node_name()
		add_child(root)
		t.root = root
		if kinds.has(kind):
			var k = kinds[kind]
			var body: Node3D = k.instantiate() if k is PackedScene else k.call()
			root.add_child(body)
			if not _has_collider(body):
				_add_box_collider(root, body)
		else:
			_build_primitive(root, kind, t)
	t.root.set_meta("rosh_name", n)
	return t


func _place(t: Dictionary, r: Dictionary) -> void:
	var root: Node3D = t.root
	var size := maxf(_f(r, "size", 1.0), 0.01)  # 0 would make the maths singular
	var where := Vector3(_f(r, "x", 0.0), _f(r, "y", t.base_y), _f(r, "z", 0.0))
	root.global_position = where
	root.rotation_degrees.y = _f(r, "turn", 0.0)
	var shown := is_shown(r)
	root.visible = shown
	_set_solid(root, shown)
	var height := 1.0
	if t.adopted:
		root.scale = t.base_scale * size
		height = _height_of(root) / maxf(root.scale.y, 0.001)
		_tint(root, r.get("color"))
		if root.has_method("_rosh_changed"):
			root.call("_rosh_changed", r)
	elif t.body:
		var dims := Vector3(_f(r, "width", 1.0), _f(r, "height", 1.0), _f(r, "depth", 1.0)) * size
		_size_primitive(t, dims)
		height = dims.y
		var mat := _material(r.get("color"))
		(t.body as MeshInstance3D).material_override = mat
	else:
		root.scale = Vector3.ONE * size
		height = _height_of(root) / maxf(size, 0.001)
		_tint(root, r.get("color"))
	# The protocol (rosh-portal/placement.py): with no y a thing stands on the ground; a plain
	# shape's y is its middle, a model's its base. The record decides, not how this game draws
	# it: an unshaped "stone_1" drawn as the game's rock is still a plain thing to the room.
	if r.has("y") and not t.adopted and plain_record(r):
		var h := height if t.body else _record_height(r)
		root.global_position.y = where.y - h / 2.0
	var title := str(r.get("label", "")).trim_prefix('"').trim_suffix('"')
	var on_face := _board(t, r, title, shown)
	_label(t, "" if on_face else title, height * root.scale.y + 0.4)
	if t.label:
		t.label.visible = shown
	_post(t, r, shown)


const FACE_MAX_DEPTH := 0.3
const FACE_PIXEL := 0.002   # metres per pixel of face text


## A board's words are on its face (P-058), as the browser draws them (rosh-adapter-threejs.js
## boardAxis / drawBoardFace): a plain box at most 0.3 thick and at least three times as wide
## and tall as it is thick carries its label (title) and description on both faces, and the
## floating label steps aside. Returns whether it did.
func _board(t: Dictionary, r: Dictionary, title: String, shown: bool) -> bool:
	for f in t.faces:
		f.queue_free()
	t.faces = []
	var body := str(r.get("description", "")).trim_prefix('"').trim_suffix('"').replace("\\n", "\n")
	title = title.replace("\\n", "\n")
	if not show_labels or not shown or (title == "" and body == "") or not t.body or r.get("door_to"):
		return false
	if not (t.body.mesh is BoxMesh) or t.kind not in ["cube", "box", "block"]:
		return false
	var size := maxf(_f(r, "size", 1.0), 0.01)
	var d := Vector3(_f(r, "width", 1.0), _f(r, "height", 1.0), _f(r, "depth", 1.0)) * size
	var thin := func(a: float, p: float, q: float) -> bool:
		return a <= FACE_MAX_DEPTH and a * 3.0 <= minf(p, q) and minf(p, q) >= 0.4
	var normal: Vector3
	var w: float
	if thin.call(d.z, d.x, d.y):
		normal = Vector3(0, 0, 1)
		w = d.x
	elif thin.call(d.x, d.z, d.y):
		normal = Vector3(1, 0, 0)
		w = d.z
	else:
		return false
	var h := d.y
	var pad := minf(w, h) * 0.07
	var max_w := (w - 2.0 * pad) / FACE_PIXEL
	var max_h := (h - 2.0 * pad) / FACE_PIXEL
	# As the browser fits them: the title as big as fits a third of the board (all of it,
	# alone), then the words as big as fit the rest.
	var title_room := max_h * 0.34 if body != "" else max_h
	var title_fs := _fit(title, max_w, title_room, 140, 1.15) if title != "" else 0
	var used := (_lines(title, max_w, title_fs) * title_fs * 1.15 + title_fs * 0.35) if title != "" else 0.0
	var body_fs := _fit(body, max_w, max_h - used, 64, 1.3) if body != "" else 0
	var bg: Color = (t.body.material_override as StandardMaterial3D).albedo_color
	var ink := Color.html("#1b1d22") if bg.get_luminance() > 0.5 else Color.html("#f4f2ec")
	var centre: Vector3 = (t.root as Node3D).global_position + Vector3(0, h / 2.0, 0)
	var thick := d.z if normal.z != 0 else d.x
	for side in [1.0, -1.0]:
		for part in [[title, title_fs, 0.0, true], [body, body_fs, used, false]]:
			if part[0] == "":
				continue
			var l := Label3D.new()
			l.text = part[0]
			l.font_size = part[1]
			l.pixel_size = FACE_PIXEL
			l.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
			l.width = max_w
			l.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
			l.vertical_alignment = VERTICAL_ALIGNMENT_TOP
			l.modulate = ink
			l.outline_size = 0
			l.double_sided = false
			if part[3]:
				l.outline_size = 2   # a bold-ish title, in its own colour
				l.outline_modulate = ink
			add_child(l)
			l.global_position = centre + normal * side * (thick / 2.0 + 0.005)
			l.look_at(l.global_position - normal * side, Vector3.UP)  # -Z into the board: read from outside
			# The text box's top-left at the board's, inside the margin, below the title for the words.
			l.offset = Vector2(-max_w / 2.0, max_h / 2.0 - part[2])
			t.faces.append(l)
	return true


## Lines `text` wraps to at `fs` in `max_w` pixels: a letter is about 0.55 of the type size wide.
static func _lines(text: String, max_w: float, fs: int) -> int:
	var n := 0
	for para in text.split("\n"):
		n += maxi(1, ceili(para.length() * 0.55 * fs / max_w))
	return n


## The biggest type size, from `top` down to 16, at which `text` fits `max_w` x `max_h` pixels.
static func _fit(text: String, max_w: float, max_h: float, top: int, leading: float) -> int:
	for fs in range(top, 15, -2):
		if _lines(text, max_w, fs) * fs * leading <= max_h:
			return fs
	return 16


## `mount: post` stands a raised thing on a post down to the ground (P-058), drawn as the
## browser draws it (templates/world.html syncMountPosts): dark grey, thin, from its bottom.
func _post(t: Dictionary, r: Dictionary, shown: bool) -> void:
	var root: Node3D = t.root
	var bottom := root.global_position.y
	var wanted := shown and str(r.get("mount", "")).strip_edges().trim_prefix('"').trim_suffix('"').to_lower() == "post" \
		and bottom > 0.02
	if not wanted:
		if t.post:
			t.post.queue_free()
			t.post = null
		return
	if not t.post:
		t.post = MeshInstance3D.new()
		var mesh := CylinderMesh.new()
		mesh.radial_segments = 12
		t.post.mesh = mesh
		t.post.material_override = _material("#4a4a4a")
		add_child(t.post)
	var size := maxf(_f(r, "size", 1.0), 0.01)
	var across := maxf(_f(r, "width", 1.0), _f(r, "depth", 1.0)) * size
	var radius := clampf(across * 0.05, 0.03, 0.08)
	var cyl: CylinderMesh = t.post.mesh
	cyl.top_radius = radius
	cyl.bottom_radius = radius
	cyl.height = bottom
	t.post.global_position = Vector3(root.global_position.x, bottom / 2.0, root.global_position.z)


# ---- Plain shapes ------------------------------------------------------------

func _build_primitive(root: Node3D, kind: String, t: Dictionary) -> void:
	var mesh := MeshInstance3D.new()
	match kind:
		"sphere", "ball":
			mesh.mesh = SphereMesh.new()
		"cylinder":
			mesh.mesh = CylinderMesh.new()
		"cone":
			var cone := CylinderMesh.new()
			cone.top_radius = 0.0
			mesh.mesh = cone
		"pyramid":  # a four-sided cone, as the browser draws it (4 Dec: it was a box)
			var pyramid := CylinderMesh.new()
			pyramid.top_radius = 0.0
			pyramid.radial_segments = 4
			pyramid.rings = 1
			mesh.mesh = pyramid
		"torus":
			mesh.mesh = TorusMesh.new()
		"plane":
			mesh.mesh = BoxMesh.new()  # a thin box: a plane you can stand on
		_:
			mesh.mesh = BoxMesh.new()
	root.add_child(mesh)
	var body := StaticBody3D.new()
	var shape := CollisionShape3D.new()
	shape.shape = BoxShape3D.new()
	body.add_child(shape)
	root.add_child(body)
	t.body = mesh
	t.shape = shape


## A plain shape to the room (placement.PLAIN_SHAPES): no shape, or one of these, and not a door.
static func plain_record(r: Dictionary) -> bool:
	var shape := str(r.get("shape", "")).strip_edges().trim_prefix('"').trim_suffix('"').to_lower()
	if shape == "door" or str(r.get("door_to", "")) != "":
		return false
	return shape == "" or shape in PLAIN_SHAPES


## The room's height for a plain thing: height, else size, else 1 (placement.height).
static func _record_height(r: Dictionary) -> float:
	return maxf(_f(r, "height", _f(r, "size", 1.0)), 0.01)


func _size_primitive(t: Dictionary, dims: Vector3) -> void:
	var mesh: MeshInstance3D = t.body
	if t.kind == "plane":
		dims.y = 0.05
	var m = mesh.mesh
	if m is BoxMesh:
		m.size = dims
	elif m is SphereMesh:
		m.radius = dims.x / 2.0
		m.height = dims.y
		mesh.scale = Vector3(1, 1, dims.z / maxf(dims.x, 0.001))
	elif m is CylinderMesh:
		m.bottom_radius = dims.x / 2.0
		if m.top_radius > 0.0:
			m.top_radius = dims.x / 2.0
		m.height = dims.y
		mesh.scale = Vector3(1, 1, dims.z / maxf(dims.x, 0.001))
	elif m is TorusMesh:
		m.outer_radius = dims.x / 2.0
		m.inner_radius = dims.x / 4.0
	# The mesh is built up from the root; _place lowers the root when the room gave a y (its middle).
	var h: float = 0.25 if t.kind == "torus" else dims.y
	mesh.position.y = h / 2.0
	(t.shape.shape as BoxShape3D).size = Vector3(dims.x, h, dims.z)
	t.shape.position.y = h / 2.0


# ---- Looks ---------------------------------------------------------------

func _material(colour) -> StandardMaterial3D:
	var key := str(colour) if colour != null else ""
	if not _materials.has(key):
		var m := StandardMaterial3D.new()
		m.albedo_color = RoshColors.parse(key) if key != "" else RoshColors.parse("gray")  # the browser's default
		m.roughness = 0.8
		_materials[key] = m
	return _materials[key]


func _tint(node: Node, colour) -> void:
	# A colour said to the game's own thing paints all of it; no colour gives its own looks back.
	var mat: StandardMaterial3D = _material(colour) if colour != null and str(colour) != "" else null
	var meshes: Array = node.find_children("*", "MeshInstance3D", true, false)
	if node is MeshInstance3D:
		meshes.append(node)
	for mesh in meshes:
		if mesh.has_meta("rosh_keep_look"):
			continue
		var id: int = mesh.get_instance_id()
		if not _own_looks.has(id):
			_own_looks[id] = mesh.material_override
		mesh.material_override = mat if mat else _own_looks[id]


func _label(t: Dictionary, text: String, above: float) -> void:
	if not show_labels or text == "":
		if t.label:
			t.label.queue_free()
			t.label = null
		return
	if not t.label:
		var l := Label3D.new()
		l.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		l.font_size = 64
		l.pixel_size = 0.01
		l.outline_size = 12
		l.no_depth_test = false
		add_child(l)
		t.label = l
	t.label.text = text
	t.label.global_position = (t.root as Node3D).global_position + Vector3(0, above, 0)


# ---- Solidity ------------------------------------------------------------

func _has_collider(node: Node) -> bool:
	return node is CollisionObject3D or not node.find_children("*", "CollisionObject3D", true, false).is_empty()


func _add_box_collider(root: Node3D, body: Node3D) -> void:
	var box := _aabb_of(body)
	if box.size == Vector3.ZERO:
		return
	var sb := StaticBody3D.new()
	var shape := CollisionShape3D.new()
	var b := BoxShape3D.new()
	b.size = box.size
	shape.shape = b
	shape.position = box.get_center()
	sb.add_child(shape)
	root.add_child(sb)


func _set_solid(node: Node, on: bool) -> void:
	var bodies: Array = node.find_children("*", "CollisionObject3D", true, false)
	if node is CollisionObject3D:
		bodies.append(node)
	for b in bodies:
		if not b.has_meta("rosh_layer"):
			b.set_meta("rosh_layer", b.collision_layer)
		b.collision_layer = b.get_meta("rosh_layer") if on else 0


func _aabb_of(node: Node3D) -> AABB:
	# In the node's own space, so a parent's scale isn't counted twice.
	var box := AABB()
	var first := true
	var inv := node.global_transform.affine_inverse()
	# Shapes only: a light's reach isn't the thing's size.
	for m in node.find_children("*", "GeometryInstance3D", true, false) + ([node] if node is GeometryInstance3D else []):
		var b: AABB = (inv * m.global_transform) * (m as GeometryInstance3D).get_aabb()
		box = b if first else box.merge(b)
		first = false
	return box


func _height_of(node: Node3D) -> float:
	var box := _aabb_of(node)
	return (box.position.y + box.size.y) * node.scale.y


# ---- Small things --------------------------------------------------------

static func rosh_name(s: String) -> String:
	var rx := RegEx.create_from_string("[^a-z0-9_]")
	return rx.sub(s.to_snake_case().to_lower(), "", true)


static func _f(r: Dictionary, key: String, fallback: float) -> float:
	var v = r.get(key)
	if v == null:
		return fallback
	if typeof(v) in [TYPE_FLOAT, TYPE_INT]:
		return float(v)
	var s := str(v).strip_edges().trim_prefix('"').trim_suffix('"')
	return float(s) if s.is_valid_float() else fallback


static func _num(v: float) -> String:
	return str(snappedf(v, 0.01))


static func _value(v) -> String:
	if typeof(v) in [TYPE_FLOAT, TYPE_INT]:
		return _num(float(v))
	var s := str(v)
	return '"%s"' % s if " " in s else s
