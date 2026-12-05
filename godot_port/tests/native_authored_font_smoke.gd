extends "res://tests/native_modal_focus_smoke.gd"

var found := false

func _run() -> void:
	Engine.max_fps = 90
	var game := TestSupport.resolve_game_dir(OS.get_cmdline_user_args())
	if game.is_empty():
		printerr("FAIL missing original readonly game directory")
		quit(2)
		return
	var before := _original_hashes(game)
	player = load("res://scenes/adv_player.tscn").instantiate()
	player.game_dir = game
	player.start_in_title = false
	player.start_scenario = "00_B014"
	save_dir = TestSupport.configure_player_saves(player, "native_font_live")
	root.add_child(player)
	if await _wait(func() -> bool: return player.is_initialized and player.host != null, 750):
		player.host.message_output.connect(_capture)
		for step in range(1250):
			await process_frame
			if found:
				break
			if step % 6 == 0 and player.host.is_waiting_input:
				player._advance_line()
	await _teardown()
	if found and before == _original_hashes(game):
		print("PASS original styled dialogue Font(36) with 38px line height and no visible control bytes")
		quit(0)
	else:
		printerr("FAIL original styled dialogue not verified")
		quit(1)

func _capture(sprite: Host.HostSprite) -> void:
	if sprite.text_content.begins_with("\\s;36:\\h;38:"):
		var style := sprite.display_message_style()
		found = not sprite.display_text().begins_with("\\s") and style.font.size == 36 and style.arrange.line_height == 38
		print("font live - raw marker size 36 height 38; styled=", found, " visible chars=", sprite.display_text().length())
