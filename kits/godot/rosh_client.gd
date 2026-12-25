class_name RoshClient
extends Node
## Talks to one live Rosh room over its websocket. It sends Rosh and reports what
## the room did; it knows nothing about drawing. The server owns the room, so a
## change typed here is seen by every other view of it (browser, terminal, engines).

signal connected(user_id: String, state: Dictionary)
## A change to the room: things made, changed and removed. `by_me` is true for your own.
signal changed(created: Dictionary, updated: Dictionary, deleted: Array, command: String, by_me: bool)
## The whole room again (a reset, or a reseed by the owner).
signal replaced(state: Dictionary)
signal said(text: String, by_me: bool)
signal note(text: String)
signal rejected(text: String, mine: bool)
signal disconnected(reason: String)

const PING_SECONDS := 25.0

var socket := WebSocketPeer.new()
var user_id := ""
var world_id := ""
var _state := WebSocketPeer.STATE_CLOSED
var _next_id := 0
var _mine := {}
var _since_ping := 0.0


## Join a room by its socket address, e.g. ws://127.0.0.1:5001/ws/world/space-try-AbC123.
func join(ws_url: String) -> Error:
	world_id = ws_url.get_slice("/ws/world/", 1)
	socket.inbound_buffer_size = 4 * 1024 * 1024  # a big room's first snapshot is large
	return socket.connect_to_url(ws_url)


func is_open() -> bool:
	return socket.get_ready_state() == WebSocketPeer.STATE_OPEN


## Send one line (or several) of Rosh. Returns the request id the reply will carry.
func send_rosh(command: String, from_rule := "") -> String:
	_next_id += 1
	var rid := "godot-%d" % _next_id
	var message := {"type": "ROSH_COMMAND", "request_id": rid, "command": command}
	if from_rule != "":
		message["from_rule"] = from_rule
	if not is_open():
		rejected.emit("Not connected to a room, so nothing was sent.", true)
		return ""
	_mine[rid] = true
	socket.send_text(JSON.stringify(message))
	return rid


func _process(delta: float) -> void:
	socket.poll()
	var now := socket.get_ready_state()
	if now == WebSocketPeer.STATE_OPEN:
		_since_ping += delta
		if _since_ping > PING_SECONDS:
			_since_ping = 0.0
			socket.send_text(JSON.stringify({"type": "PING"}))
		while socket.get_available_packet_count() > 0:
			_handle(socket.get_packet().get_string_from_utf8())
	elif now == WebSocketPeer.STATE_CLOSED and _state != WebSocketPeer.STATE_CLOSED:
		# Was open, or was trying to open: either way, say so once.
		var why := socket.get_close_reason()
		disconnected.emit("closed (%d%s)" % [socket.get_close_code(), ": " + why if why != "" else ""])
	_state = now


func _handle(text: String) -> void:
	var m = JSON.parse_string(text)
	if typeof(m) != TYPE_DICTIONARY:
		return
	var kind := str(m.get("type", ""))
	var rid := str(m.get("request_id", ""))
	var mine := _mine.has(rid)
	_mine.erase(rid)
	var by_me := user_id != "" and str(m.get("by", "")) == user_id
	match kind:
		"CONNECTED":
			user_id = str(m.get("user_id", ""))
			connected.emit(user_id, _dict(m.get("state")))
		"CONFIRMED_ROSH":
			var d := _dict(m.get("state_delta"))
			changed.emit(_dict(d.get("created")), _dict(d.get("updated")), _list(d.get("deleted")),
					str(m.get("command", "")), by_me)
			if str(m.get("message", "")) != "":
				note.emit(str(m["message"]))
			for item in _list(m.get("inspection")):
				note.emit(_inspection_line(item))
		"REJECTED":
			rejected.emit(str(m.get("message", "That wasn't accepted.")), mine)
		"SAY":
			said.emit(str(m.get("text", "")), by_me)
		"CHAT":
			note.emit("%s: %s" % [str(m.get("by", "someone")).get_slice("_", 0), str(m.get("message", ""))])
		"NOTE":
			note.emit(str(m.get("message", "")))
		"SYSTEM_MSG":
			note.emit(str(m.get("message", "")))
			if m.has("state"):
				replaced.emit(_dict(m.get("state")))
		"WORLD_RESET":
			replaced.emit({"objects": {}})
		"USER_JOINED", "USER_LEFT":
			note.emit("%s: %d here." % ["Someone joined" if kind == "USER_JOINED" else "Someone left",
					int(m.get("user_count", 0))])


func _inspection_line(item) -> String:
	var d := _dict(item)
	var value = d.get("value")
	if typeof(value) == TYPE_DICTIONARY:
		var words := str(value.get("label", d.get("key", "")))
		if str(value.get("description", "")) != "":
			words += ": " + str(value["description"])
		return words
	return "%s: %s" % [str(d.get("key", "")), str(value)]


static func _dict(v) -> Dictionary:
	return v if typeof(v) == TYPE_DICTIONARY else {}


static func _list(v) -> Array:
	return v if typeof(v) == TYPE_ARRAY else []
