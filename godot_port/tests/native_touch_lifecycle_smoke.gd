extends "res://tests/smoke_test_base.gd"
## Display-backed engine touch events and application notifications. This is
## not an Android hardware test.

const Adv = preload("res://scripts/adv_player.gd")
const Host = preload("res://scripts/csx_host.gd")
const VM = preload("res://scripts/csx_vm.gd")

class ProjectionProbe extends Adv:
	func _ready() -> void:
		pass

func _init() -> void:
	call_deferred("_run")


func _run() -> void:
	var host := Host.new()
	var player := ProjectionProbe.new()
	player.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	var window := Host.HostWindow.new(host)
	var vm := VM.new(host)
	var filter := Host.HostInputFilter.new(host)
	host.platform_input_events = true
	filter.input_assignments = {"button:5": [{"device": "keyboard", "key": KEY_Q}]}
	filter.open_filter(0, window)
	root.add_child(player)
	player.host = host
	player.vm = vm
	var lower := _new_button(host, 1, "AUTHORED_LOWER")
	window.add_sprite(1, lower)
	player._sync_host_sprite_children(window.root_sprites, player, {}, false)
	await process_frame
	expect(Input.is_emulating_mouse_from_touch(), "Sliders need Godot's touch-to-mouse emulation")

	var location := Vector2(40, 40)
	_touch(0, location, true)
	_tap(1, location)
	_touch(0, location, false)
	expect(host.pending_command_count() == 1, "Same-control second finger cannot duplicate the authored action")
	host.begin_command_scope("touch-cancel")
	_touch(0, location, true)
	_touch(0, location, false, true)
	expect(host.pending_command_count() == 0, "An OS-canceled touch may not activate an authored button")

	var press := InputEventKey.new()
	press.keycode = KEY_Q
	press.pressed = true
	expect(host.forward_platform_input(press), "Fixture delivers a held mapped key")
	var frame := VM.StackFrame.new("Foreground")
	host.queue_scoped_input_press(window.get_instance_id(), frame, 4, filter)
	expect(host.has_pending_platform_input() and host.has_pending_scoped_input_press(), "Fixture holds both edge types")
	_touch(0, location, true)
	player.notification(Node.NOTIFICATION_APPLICATION_PAUSED)
	expect(root.gui_disable_input, "Suspend drops the viewport's capture")
	expect(not host.has_pending_platform_input() and not host.has_pending_scoped_input_press(),
		"Neither a held physical edge nor a scoped cancel crosses application suspension")
	_touch(0, location, false)
	_tap(0, location)
	expect(host.pending_command_count() == 0, "Touch/release while paused cannot activate the authored button")
	player.notification(Node.NOTIFICATION_APPLICATION_RESUMED)
	expect(not root.gui_disable_input, "Resume restores viewport input previously blocked by this runtime")
	_tap(0, location)
	expect(host.pending_command_count() == 1, "After resume a fresh tap produces exactly one authored action")

	var overlay := _new_button(host, 3, "AUTHORED_TOP")
	overlay.btn_normal_img.fill_rect(Rect2i(4, 0, 4, 8), Color.TRANSPARENT)
	(overlay.btn_normal_tex as ImageTexture).update(overlay.btn_normal_img)
	overlay.send_command("", '<basic_flag hit_transparency="false"/>')
	window.add_sprite(0, overlay)
	player._sync_host_sprite_children(window.root_sprites, player, {}, false)
	await process_frame
	host.begin_command_scope("touch-picking")
	_tap(0, Vector2(61, 41))
	expect(host.peek_last_command_for_window(window.get_instance_id()).get("id") == "AUTHORED_LOWER",
		"A transparent texel passes touch to the lower control")
	host.begin_command_scope("touch-picking-opaque")
	_tap(0, Vector2(25, 41))
	expect(host.peek_last_command_for_window(window.get_instance_id()).get("id") == "AUTHORED_TOP",
		"An opaque texel captures touch in the upper control")

	await _slider_lifecycle(player, host, window)
	root.gui_disable_input = true
	player.notification(Node.NOTIFICATION_APPLICATION_PAUSED)
	player.notification(Node.NOTIFICATION_APPLICATION_RESUMED)
	expect(root.gui_disable_input, "Resume must not enable input disabled by an unrelated owner")
	root.gui_disable_input = false
	player.notification(Node.NOTIFICATION_APPLICATION_PAUSED)
	player._shutdown_runtime_session()
	expect(not root.gui_disable_input, "Shutdown releases a suspended run's viewport input hold")
	player.free()
	filter.close_filter()
	finish_success("PASS native touch selection, cancellation and application lifecycle")


func _slider_lifecycle(player: ProjectionProbe, host: Host, window: Host.HostWindow) -> void:
	host.begin_command_scope("slider-lifecycle")
	var source := Host.HostSprite.new(2, host)
	source.fields["control_type"] = "scroll_bar"
	source.fields["form_item_id"] = "AUTHORED_SLIDER"
	source.fields["scroll_horz_range"] = 100
	source.fields["scroll_horz_pos"] = 20
	source.position = Vector2i(120, 120)
	source.size = Vector2i(150, 20)
	source.is_visible = true
	window.add_sprite(0, source)
	player._sync_host_sprite_children(window.root_sprites, player, {}, false)
	var wrapper: Control = player.host_sprite_controls[source.get_instance_id()]
	var slider := wrapper.get_node("NativeScroll") as Slider
	await process_frame
	var start := Vector2(151, 130)
	var end := Vector2(234, 130)
	_touch(0, start, true)
	_drag(end, end - start)
	expect(slider.get_meta("native_drag_active", false) and int(source.fields.scroll_horz_pos) > 50,
		"Primary touch drag updates the authored Host scrollbar value")
	_touch(0, end, false, true)
	expect(not slider.get_meta("native_drag_active", false), "OS touch cancel ends the drag")

	_touch(0, start, true)
	var held_value := int(source.fields.scroll_horz_pos)
	var queued := host.pending_commands_snapshot()
	player.notification(Node.NOTIFICATION_APPLICATION_PAUSED)
	expect(not slider.get_meta("native_drag_active", false), "Suspend releases the projected scrollbar grab")
	player.notification(Node.NOTIFICATION_APPLICATION_RESUMED)
	_drag(end, end - start)
	_touch(0, end, false)
	expect(int(source.fields.scroll_horz_pos) == held_value and host.pending_commands_snapshot() == queued,
		"An interrupted gesture cannot mutate the scrollbar or emit commands after resume")
	_touch(0, start, true)
	_drag(end, end - start)
	_touch(0, end, false)
	expect(not slider.get_meta("native_drag_active", false) and int(source.fields.scroll_horz_pos) > held_value,
		"A fresh drag recovers without stale internal grab state")

	_touch(0, start, true)
	var art := wrapper.get_node("NativeScrollArt") as Control
	art.apply(slider, source, false, true, false)
	expect(not slider.get_meta("native_drag_active", false), "Modal transfer terminates the lower scrollbar grab")
	var pos_after_transfer := int(source.fields.scroll_horz_pos)
	art.apply(slider, source, true, true, false)
	_drag(end, end - start)
	_touch(0, end, false)
	expect(int(source.fields.scroll_horz_pos) == pos_after_transfer,
		"Reopening the lower surface cannot resurrect a drag started before the modal")


func _new_button(host: Host, serial: int, id: String) -> Host.HostSprite:
	var button := Host.HostSprite.new(serial, host)
	button.is_button = true
	button.is_visible = true
	button.btn_id = id
	button.position = Vector2i(12, 12)
	button.size = Vector2i(64, 64)
	var image := Image.create_empty(8, 8, false, Image.FORMAT_RGBA8)
	image.fill(Color.WHITE)
	button.btn_normal_img = image
	button.btn_normal_tex = ImageTexture.create_from_image(image)
	button.image = image
	button.texture = button.btn_normal_tex
	return button


func _tap(index: int, at: Vector2) -> void:
	_touch(index, at, true)
	_touch(index, at, false)


func _touch(index: int, at: Vector2, pressed: bool, canceled := false) -> void:
	var event := InputEventScreenTouch.new()
	event.index = index
	event.position = at
	event.pressed = pressed
	event.canceled = canceled
	Input.parse_input_event(event)
	Input.flush_buffered_events()


func _drag(at: Vector2, delta: Vector2) -> void:
	var event := InputEventScreenDrag.new()
	event.index = 0
	event.position = at
	event.relative = delta
	Input.parse_input_event(event)
	Input.flush_buffered_events()
