class_name RoshConsole
extends CanvasLayer
## A line to type Rosh into, over any game. Enter (or /) opens it, Enter sends,
## Esc goes back to playing, Up and Down bring back earlier lines.
## Lines it doesn't keep for itself (see `local_words`) go to the room.

signal submitted(text: String)
signal opened
signal closed

@export var client: RoshClient
@export var max_lines := 9
@export var hint := "Enter: say something to the world  ·  Esc: back to walking"

## Words the game answers itself instead of sending to the room: word -> Callable(rest: String).
var local_words := {}
## Plain English read here, before anything is sent: Callable(text) -> RoshRules answer.
## With it, the room is sent Rosh; without it (or when no rule fits) it's sent the words.
var translate: Callable
var typing := false

var _log: RichTextLabel
var _line: LineEdit
var _hint: Label
var _history := PackedStringArray()
var _back := 0


func _ready() -> void:
	layer = 10
	var box := VBoxContainer.new()
	box.anchor_left = 0.0
	box.anchor_right = 0.62
	box.anchor_top = 1.0
	box.anchor_bottom = 1.0
	box.offset_left = 14
	box.offset_bottom = -12
	box.grow_vertical = Control.GROW_DIRECTION_BEGIN
	box.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(box)

	_log = RichTextLabel.new()
	_log.fit_content = true
	_log.scroll_active = false
	_log.bbcode_enabled = false
	_log.mouse_filter = Control.MOUSE_FILTER_IGNORE
	_log.add_theme_color_override("default_color", Color(1, 1, 1))
	_log.add_theme_constant_override("outline_size", 6)
	_log.add_theme_color_override("font_outline_color", Color(0, 0, 0, 0.85))
	_log.add_theme_font_size_override("normal_font_size", 17)
	box.add_child(_log)

	_line = LineEdit.new()
	_line.placeholder_text = "make a tree   ·   make the hut red   ·   help"
	_line.add_theme_font_size_override("font_size", 18)
	_line.max_length = 300
	_line.keep_editing_on_text_submit = true  # 4.4+: otherwise typing stops after each line
	_line.visible = false
	_line.text_submitted.connect(_on_submit)
	box.add_child(_line)

	_hint = Label.new()
	_hint.text = hint
	_hint.add_theme_font_size_override("font_size", 13)
	_hint.modulate = Color(1, 1, 1, 0.7)
	_hint.mouse_filter = Control.MOUSE_FILTER_IGNORE
	box.add_child(_hint)

	if client:
		bind(client)


func bind(c: RoshClient) -> void:
	if client and client != c:
		unbind(client)
	client = c
	for pair in _handlers(c):
		pair[0].connect(pair[1])


func unbind(c: RoshClient) -> void:
	for pair in _handlers(c):
		if pair[0].is_connected(pair[1]):
			pair[0].disconnect(pair[1])


func _handlers(c: RoshClient) -> Array:
	return [[c.changed, _on_changed], [c.said, _on_said], [c.note, _on_note],
			[c.rejected, _on_rejected], [c.disconnected, _on_disconnected]]


func _on_said(text: String, by_me: bool) -> void:
	say(text if by_me else "The room says: " + text, Color(1, 0.9, 0.55))


func _on_note(text: String) -> void:
	say(text, Color(0.75, 0.85, 1))


func _on_disconnected(why: String) -> void:
	say("Lost the room: " + why, Color(1, 0.55, 0.5))


func _on_rejected(text: String, mine: bool) -> void:
	if mine:
		say(text, Color(1, 0.55, 0.5))


func open() -> void:
	typing = true
	_line.visible = true
	_line.grab_focus()
	opened.emit()


func close() -> void:
	typing = false
	_line.release_focus()
	_line.visible = false
	closed.emit()


## Add a line to the log, as plain text (nothing in it is read as markup).
func say(text: String, colour := Color.WHITE) -> void:
	for line in text.split("\n"):
		if _log.get_paragraph_count() > max_lines:
			_log.remove_paragraph(0)
		_log.push_color(colour)
		_log.add_text(line)
		_log.pop()
		_log.newline()


func _input(event: InputEvent) -> void:
	if not (event is InputEventKey and event.pressed and not event.echo):
		return
	var key: Key = event.keycode
	if not typing and key in [KEY_ENTER, KEY_KP_ENTER, KEY_SLASH]:
		get_viewport().set_input_as_handled()
		open()
	elif typing and key == KEY_ESCAPE:
		get_viewport().set_input_as_handled()
		close()
	elif typing and key in [KEY_UP, KEY_DOWN] and not _history.is_empty():
		get_viewport().set_input_as_handled()
		_back = clampi(_back + (1 if key == KEY_UP else -1), 0, _history.size())
		_line.text = "" if _back == 0 else _history[_history.size() - _back]
		_line.caret_column = _line.text.length()


func _on_submit(text: String) -> void:
	text = text.strip_edges()
	_line.clear()
	_back = 0
	if text == "":
		close()
		return
	_history.append(text)
	var word := text.get_slice(" ", 0).to_lower()
	if local_words.has(word):
		say("> " + text, Color(0.7, 0.7, 0.7))
		local_words[word].call(text.substr(word.length()).strip_edges())
	else:
		submitted.emit(text)
		send(text)
	_line.grab_focus()


## Say something to the room: read as Rosh here if the rules can, else sent as typed
## (the server may know words the rules don't). Returns the lines sent.
func send(text: String) -> Array:
	if not client:
		return []
	if translate.is_valid():
		var answer: Dictionary = translate.call(text)
		if answer.has("rosh"):
			client.send_rosh("\n".join(PackedStringArray(answer["rosh"])))
			return answer["rosh"]
	client.send_rosh(text)
	return [text]


func _on_changed(created: Dictionary, updated: Dictionary, deleted: Array, command: String, by_me: bool) -> void:
	if command == "" or command.begins_with("send click_") or (created.is_empty() and updated.is_empty() and deleted.is_empty()):
		return
	# The change, as the Rosh it became: what the room will keep in its history.
	var lines := command.split("\n")
	var who := "you" if by_me else "someone"
	say("%s: %s%s" % [who, lines[0], "  (+%d lines)" % (lines.size() - 1) if lines.size() > 1 else ""],
			Color(0.6, 1, 0.75) if by_me else Color(0.55, 0.9, 1))
