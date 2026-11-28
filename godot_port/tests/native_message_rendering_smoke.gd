extends SceneTree

const CsxHostClass = preload("res://scripts/csx_host.gd")
const AdvPlayerScript = preload("res://scripts/adv_player.gd")

const MESSAGE_STYLE_ID := "ID_FONT_MESSAGE"
const MESSAGE_TEXTS := [
	"[",
	"]",
	"[]",
	"[[]]",
	"left[ middle ]right [x]",
	"[color=red]literal[/color]",
	"日本語[文字]と🙂",
]


func _initialize() -> void:
	call_deferred("_run")


func _run() -> void:
	var player = AdvPlayerScript.new()
	player.host_window_canvas = Control.new()
	player.host_window_canvas.name = "TestHostWindowCanvas"
	root.add_child(player.host_window_canvas)
	player.message_label = RichTextLabel.new()
	player.message_label.bbcode_enabled = true
	root.add_child(player.message_label)
	player.is_initialized = true

	for source: String in MESSAGE_TEXTS:
		var sprite := _message_sprite(source)
		var root_formatted: String = player._format_native_message(sprite)
		player.message_label.text = root_formatted
		if not _expect(player.message_label.get_parsed_text() == source, "Root formatter did not preserve literal text %s: %s" % [source, player.message_label.get_parsed_text()]):
			quit(1)
			return
		var nested_label := RichTextLabel.new()
		nested_label.bbcode_enabled = true
		var nested_formatted: String = player._format_host_message(sprite, nested_label)
		nested_label.text = nested_formatted
		if not _expect(nested_label.get_parsed_text() == source, "Nested formatter did not preserve literal text %s: %s" % [source, nested_label.get_parsed_text()]):
			quit(1)
			return
		nested_label.free()

	if not _test_root_outline(player):
		quit(1)
		return
	if not _test_nested_outline_and_reuse(player):
		quit(1)
		return
	player.free()
	print("PASS native message bracket escaping and outline invalidation")
	quit(0)


func _message_sprite(text: String) -> CsxHostClass.HostSprite:
	var sprite := CsxHostClass.HostSprite.new()
	sprite.is_message_sprite = true
	sprite.text_content = text
	sprite.message_style = {"id": MESSAGE_STYLE_ID, "font": {"size": "18"}, "shadow": {"color": "000000H"}}
	return sprite


func _test_root_outline(player: Node) -> bool:
	var sprite := _message_sprite("outline")
	player.is_title_mode = false
	sprite.font_bordering = false
	player._on_message_output(sprite)
	if not _expect(player.message_label.get_theme_constant("outline_size") == 0, "Root outline should start disabled"):
		return false
	sprite.font_bordering = true
	player._on_message_output(sprite)
	if not _expect(player.message_label.get_theme_constant("outline_size") == 2, "Root false-to-true border change was not applied"):
		return false
	sprite.font_bordering = false
	player._on_message_output(sprite)
	if not _expect(player.message_label.get_theme_constant("outline_size") == 0, "Root true-to-false border change was not applied"):
		return false
	sprite.message_style = {"id": MESSAGE_STYLE_ID, "font": {"size": "25"}}
	player._on_message_output(sprite)
	return _expect(player.message_label.get_theme_font_size("normal_font_size") == 25, "Root style-only change was not applied")


func _test_nested_outline_and_reuse(player: Node) -> bool:
	var sprite := _message_sprite("nested")
	var seen := {}
	player._sync_host_sprite(sprite, player.host_window_canvas, seen, false)
	var wrapper: Control = player.host_sprite_controls[sprite.get_instance_id()]
	var label: RichTextLabel = wrapper.get_node("NativeText")
	if not _expect(label.get_theme_constant("outline_size") == 0, "Nested outline should start disabled"):
		return false
	sprite.font_bordering = true
	player._sync_host_sprite(sprite, player.host_window_canvas, seen, false)
	if not _expect(label.get_theme_constant("outline_size") == 2, "Nested false-to-true border change was not applied"):
		return false
	sprite.font_bordering = false
	player._sync_host_sprite(sprite, player.host_window_canvas, seen, false)
	if not _expect(label.get_theme_constant("outline_size") == 0, "Nested true-to-false border change was not applied"):
		return false
	sprite.message_style = {"id": MESSAGE_STYLE_ID, "font": {"size": "24"}, "shadow": {"color": "000000H"}}
	player._sync_host_sprite(sprite, player.host_window_canvas, seen, false)
	if not _expect(label.get_theme_font_size("normal_font_size") == 24, "Nested style-only change was not applied"):
		return false
	sprite.message_style = {}
	player._sync_host_sprite(sprite, player.host_window_canvas, seen, false)
	if not _expect(label.get_theme_constant("outline_size") == 0, "Style reset/reuse retained stale outline state"):
		return false
	var sprite_id := sprite.get_instance_id()
	player.host_sprite_controls.erase(sprite_id)
	wrapper.free()
	return _expect(not is_instance_valid(wrapper), "Removed nested sprite wrapper was not released")


func _expect(condition: bool, message: String) -> bool:
	if not condition:
		printerr("FAIL ", message)
	return condition
