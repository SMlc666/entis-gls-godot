extends "res://tests/native_modal_focus_smoke.gd"
## Compare pointer and painted positions with the actual slot labels produced
## by the original Save/Load script, not with the Godot slider value alone.

func _run() -> void:
	Engine.max_fps = 120
	var game := TestSupport.resolve_game_dir(OS.get_cmdline_user_args())
	if game.is_empty():
		quit(2)
		return
	var before := _original_hashes(game)
	if await _boot(game, false) and _expect(await _wait(_story_ready, 1800), "Story ready"):
		for action: String in ["SAVE", "LOAD"]:
			if not _expect(_activate(_find("ID_" + action)), "Open " + action):
				break
			var page := await _wait_page(SAVE_LOAD, "ID_PAGE_" + action)
			if page == null:
				break
			await create_timer(0.6).timeout
			await _inspect_scroll(page)
			_tap(KEY_ESCAPE)
			if not _expect(await _wait(_story_ready, 800), "Return to Story"):
				break
	await _teardown()
	_expect(not before.has("") and before == _original_hashes(game), "Original resource hashes unchanged")
	for error: String in errors:
		printerr("FAIL ", error)
	if errors.is_empty():
		print("PASS authored Save/Load scrollbar initial, top, bottom, middle and return")
	quit(0 if errors.is_empty() else 1)


func _inspect_scroll(page: Host.HostSprite) -> void:
	var bar: Host.HostSprite
	for child in page.children:
		if child is Host.HostSprite and child.fields.get("scroll_axis") == "vert":
			bar = child
			break
	var slider := _slider(bar)
	var art := _control(bar, "NativeScrollArt")
	if not _expect(slider != null and art != null and slider.editable, "Active authored vertical scrollbar"):
		return
	for edge: String in ["initial", "top", "bottom", "middle", "top"]:
		if edge != "initial":
			var y := 2.0 if edge == "top" else (slider.size.y - 2.0 if edge == "bottom" else slider.size.y * 0.5)
			var mouse := slider.get_global_transform() * Vector2(slider.size.x * 0.5, y)
			for pressed: bool in [true, false]:
				var ev := InputEventMouseButton.new()
				ev.button_index = MOUSE_BUTTON_LEFT
				ev.position = mouse
				ev.global_position = mouse
				ev.pressed = pressed
				root.push_input(ev, true)
			await create_timer(0.45).timeout
		var card := page.find_form_item("ID_SELECT01")
		var label := card.find_form_item("ID_NUMBER") if card != null else null
		var track: Rect2 = art.get("track_rect")
		var thumb: Rect2 = art.get("knob_rect")
		var pos := int(bar.fields["scroll_vert_pos"])
		var maximum := int(bar.fields["scroll_vert_range"])
		var visual := (thumb.get_center().y - track.position.y) / track.size.y
		var first := label.display_text() if label != null else "missing"
		var suffix := "%s %s: pos=%d/%d visual=%.3f first=%s" % [page.fields["form_page_id"], edge, pos, maximum, visual, first]
		print("SCROLL ", suffix)
		match edge:
			"initial", "top":
				_expect(pos == 0 and visual < 0.05 and first == "０１", "First page at top " + suffix)
			"bottom":
				_expect(maximum > 0 and pos == maximum and visual > 0.95 and first == "５２", "Last page at bottom " + suffix)
			"middle":
				_expect(absi(pos * 2 - maximum) <= 1 and absf(visual - 0.5) < 0.06 and first in ["２５", "２８"],
					"Middle page and thumb agree " + suffix)
