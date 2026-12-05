extends "res://tests/native_modal_focus_smoke.gd"

func _run() -> void:
	Engine.max_fps = 120
	var game := TestSupport.resolve_game_dir(OS.get_cmdline_user_args())
	var before := _fixture_hashes(game) if not game.is_empty() else []
	var failure := await _probe(game)
	await _teardown()
	if not game.is_empty() and (before.has("") or before != _fixture_hashes(game)):
		failure = "game resource hashes changed"
	if not failure.is_empty():
		printerr("FAIL native Story dialogue body: ", failure)
		quit(1)
	else:
		print("PASS native Story body tap/hold advances once; authored wheel/H/Up/button open History, and first ready click advances after it closes")
		quit(0)


func _fixture_hashes(game: String) -> Array[String]:
	var result := _original_hashes(game)
	result.append(FileAccess.get_sha256(game.path_join("system/input.xml")))
	return result


func _probe(game: String) -> String:
	if game.is_empty() or not await _boot(game, false) or not await _wait(_body_ready, 1600):
		return "fully revealed Story not reached"
	# A quick tap followed by a held press exposes conflicting raw and
	# semantic input. An all-held sequence already primes raw edge state.
	for index in range(4):
		if not await _expect_one_line(_body_point(index), 90 if index % 2 else 0):
			return "ordinary body press %d did not advance exactly once without History" % index
	# PageUp was a port-only alias, not an input.xml mapping.
	_tap(KEY_PAGEUP)
	for _frame in range(10):
		await process_frame
	if not _body_ready():
		return "unbound PageUp must not invent a Story action"
	for route: String in ["wheel", "H", "Up", "button"]:
		match route:
			"wheel":
				_pointer_button(_body_point(0), MOUSE_BUTTON_WHEEL_UP, true)
			"H":
				_tap(KEY_H)
			"Up":
				_tap(KEY_UP)
			"button":
				if not _activate(_find("ID_HISTORY")):
					return "genuine History button was not interactive"
		if await _wait_page(HISTORY, "ID_PAGE_HISTORY") == null:
			return "genuine History entry not available: " + route
		# Original History can be projected before its opening animation and
		# command flush have established ownership of the cancel poll.
		await create_timer(.42).timeout
		_tap(KEY_ESCAPE)
		if not await _wait(_body_ready, 320):
			return "History did not retire back to the Story wait: " + route
		if not await _expect_one_line(_body_point(2), 0):
			return "first ready click after History was swallowed or reopened History: " + route
	return ""


func _body_ready() -> bool:
	var close := _find("ID_CLOSE")
	return (_story_ready() and _find("ID_PAGE_HISTORY", true) == null and close != null
		and close.parent_sprite != null and close.parent_sprite.parent_sprite != null
		and close.parent_sprite.parent_sprite.transparency == 0
		and player.host.message_reveal_revision > 0 and player.host.active_messages.is_empty())


func _body_point(index: int) -> Vector2:
	var ratios := [Vector2(.13,.21), Vector2(.38,.45), Vector2(.62,.55), Vector2(.82,.66)]
	var frame := _find("ID_CLOSE").parent_sprite.parent_sprite
	var view: Control = player.host_sprite_controls[frame.get_instance_id()]
	return view.get_global_transform() * (view.size * ratios[index])


func _expect_one_line(point: Vector2, hold_frames: int) -> bool:
	var scenario: Variant = player.vm.globals_by_name.get("scObj")
	if scenario == null:
		return false
	var cursor: int = int(scenario.get_field("hitretCount"))
	var revision: int = player.host.message_reveal_revision
	_left_press(point, true)
	if DisplayServer.get_name() == "headless" and not Input.is_mouse_button_pressed(MOUSE_BUTTON_LEFT):
		_left_press(point, false)
		return false
	var escaped := false
	for _frame in range(hold_frames):
		await process_frame
		if _stack(HISTORY) or _find("ID_PAGE_HISTORY", true) != null:
			escaped = true
			break
	_left_press(point, false)
	if escaped or not await _wait(func() -> bool:
		return (_body_ready() and player.host.message_reveal_revision > revision) or _stack(HISTORY), 320):
		return false
	return _body_ready() and int(scenario.get_field("hitretCount")) == cursor + 1


func _left_press(point: Vector2, pressed: bool) -> void:
	# Viewport injection alone cannot exercise the physical fallback in
	# HostInputFilter. Mirror held state in Input on the headless runner,
	# outside the viewport so the only GUI dispatch is the explicit one.
	if DisplayServer.get_name() == "headless":
		var physical := InputEventMouseButton.new()
		physical.position = Vector2(-5000, -5000)
		physical.global_position = physical.position
		physical.button_index = MOUSE_BUTTON_LEFT
		physical.pressed = pressed
		Input.parse_input_event(physical)
		Input.flush_buffered_events()
	_pointer_button(point, MOUSE_BUTTON_LEFT, pressed)


func _pointer_button(point: Vector2, button_index: int, pressed: bool) -> void:
	var motion := InputEventMouseMotion.new()
	motion.position = point
	motion.global_position = point
	root.push_input(motion, true)
	var event := InputEventMouseButton.new()
	event.position = point
	event.global_position = point
	event.button_index = button_index
	event.pressed = pressed
	root.push_input(event, true)
