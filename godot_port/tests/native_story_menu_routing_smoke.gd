extends SceneTree

const Host = preload("res://scripts/csx_host.gd")
const TestSupport = preload("res://tests/test_support.gd")
const ROUTES := {
	"ID_HISTORY": ["HistoryWindow::run", "ID_PAGE_HISTORY"],
	"ID_CONFIG": ["ConfigWindow::run", "ID_PAGE_CONFIG"],
	"ID_SAVE": ["LoadSaveWindow::run", "ID_PAGE_SAVE"],
	"ID_LOAD": ["LoadSaveWindow::run", "ID_PAGE_LOAD"],
}

var player: Variant = null
var save_dir := ""


func _initialize() -> void:
	call_deferred("_run")


func _run() -> void:
	var command := OS.get_environment("Y2K_STORY_MENU_TEST_COMMAND")
	if command.is_empty():
		command = "ID_CONFIG"
	var game_dir := TestSupport.resolve_game_dir(OS.get_cmdline_user_args())
	if game_dir.is_empty() or not ROUTES.has(command):
		printerr("FAIL Pass the original game directory and select ID_CONFIG, ID_SAVE or ID_LOAD")
		quit(2)
		return

	var scene := load("res://scenes/adv_player.tscn") as PackedScene
	if scene == null:
		printerr("FAIL Could not load the AdvPlayer scene")
		quit(1)
		return
	player = scene.instantiate()
	if not player.has_method("_open_config_modal"):
		player.free()
		printerr("FAIL AdvPlayer script is unavailable")
		quit(1)
		return
	player.game_dir = game_dir
	player.start_in_title = false
	player.start_scenario = "00_Z000"
	save_dir = TestSupport.configure_player_saves(player, "story_menu_route")
	root.add_child(player)

	var window: Host.HostWindow = null
	for frame in range(900):
		await process_frame
		if player.is_initialized and player.host.is_waiting_input and player._native_stack_contains("AdvScreen::hitret"):
			window = player.vm.data_vars[4].get("value", null) as Host.HostWindow
			break
	if window == null or not TestSupport.uses_isolated_saves(player.host, save_dir):
		await _finish("Story menu did not reach the original input wait with isolated saves")
		return
	if command == "ID_HISTORY":
		# The original History command has nothing to open at the very
		# first wait. Fill the genuine CSX history before testing the menu.
		for index in range(4):
			player._advance_line()
			for frame in range(120):
				await process_frame
				if player.host.is_waiting_input and player._native_stack_contains("AdvScreen::hitret"):
					break
	if player.find_child("ConfigPanel", true, false) != null or player.find_child("SaveLoadPanel", true, false) != null or player.find_child("BacklogPanel", true, false) != null or player.find_child("VoiceDetailsPanel", true, false) != null:
		await _finish("Native Story startup eagerly allocated a compatibility panel")
		return
	var window_id := window.get_instance_id()
	var command_scope: int = player.host.current_command_scope()
	var targets: Array[Host.HostSprite] = []
	player._collect_native_story_menu_targets(window.root_sprites, command, targets)
	if targets.size() != 1:
		await _finish("Expected one original Story menu control for %s" % command)
		return
	var sprite_id := targets[0].get_instance_id()
	# A projected, supported Story must not open a fallback during a moment
	# when the original input owner isn't ready to handle the request.
	targets[0].enable(false)
	_request(command)
	targets[0].enable(true)
	if player.host.pending_command_count() != 0:
		await _finish("Disabled original %s must not enqueue or open a Godot fallback" % command)
		return
	_request(command)
	_request(command)
	var queued: Dictionary = player.host.peek_command_for_window(window_id)
	if (queued.get("id") != command or int(queued.get("window_id", -1)) != window_id
			or int(queued.get("scope_generation", -1)) != command_scope or int(queued.get("source_sprite_id", -1)) != sprite_id
			or not queued.get("cursor_position") is Vector2i or player.host.pending_command_count() != 1
			or player.is_config_open):
		await _finish("Expected exactly one native window/sprite-owned %s command and no project overlay: %s" % [command, str(queued)])
		return

	var modal: String = ROUTES[command][0]
	var page: String = ROUTES[command][1]
	var modal_visible := false
	for frame in range(600):
		await process_frame
		if player._native_stack_contains(modal) and _has_visible_page(window.root_sprites, page):
			modal_visible = true
			break
	if not modal_visible:
		await _finish("Native %s did not reach visible %s (vm error=%s; host error=%s)" % [command, page, player.vm.last_error, player.host.last_error])
		return
	player._open_config_modal()
	player._open_save_load_modal("load")
	if player.find_child("ConfigPanel", true, false) != null or player.find_child("SaveLoadPanel", true, false) != null:
		await _finish("Project Config/Save/Load fallback opened over the native %s modal" % command)
		return
	if player.find_child("BacklogPanel", true, false) != null:
		await _finish("Original Story menus must not stack a Godot backlog")
		return
	# Let the native opener finish activation and flush input before tapping.
	await create_timer(0.4).timeout
	_tap_key(KEY_ESCAPE)
	for frame in range(240):
		await process_frame
		if not player._native_stack_contains(modal):
			break
	if player._native_stack_contains(modal) or not player._native_stack_contains("AdvScreen::hitret"):
		await _finish("Escape must close only the original %s and return to Story (pc=%d; error=%s)" % [command, player.vm.ip, player.vm.last_error])
		return
	await _finish("", command, page)


func _request(command: String) -> void:
	if command == "ID_CONFIG":
		player._open_config_modal()
	elif command == "ID_HISTORY":
		_tap_key(KEY_PAGEUP)
	else:
		player._open_save_load_modal("save" if command == "ID_SAVE" else "load")


func _tap_key(key: Key) -> void:
	var press := InputEventKey.new()
	press.keycode = key
	press.pressed = true
	root.push_input(press)
	var release := press.duplicate() as InputEventKey
	release.pressed = false
	root.push_input(release)


func _has_visible_page(sprites: Array, page: String) -> bool:
	for sprite: Host.HostSprite in sprites:
		if str(sprite.fields.get("form_page_id", "")) == page:
			var wrapper := player.host_sprite_controls.get(sprite.get_instance_id(), null) as Control
			if wrapper != null and wrapper.is_visible_in_tree():
				return true
		if _has_visible_page(sprite.children, page):
			return true
	return false


func _finish(error: String, command: String = "", page: String = "") -> void:
	player._shutdown_runtime_session()
	player.free()
	player = null
	await process_frame
	await create_timer(0.25).timeout
	TestSupport.remove_test_saves(save_dir)
	if not error.is_empty():
		printerr("FAIL ", error)
		quit(1)
		return
	print("PASS Story alternate %s entry uses one original HostWindow command and shows %s without fallback overlay" % [command, page])
	quit(0)

func _has_replacement_settings() -> bool:
	return player.find_child("ConfigModal", true, false) != null or player.find_child("VoiceDetailsPanel", true, false) != null
