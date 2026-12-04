extends "res://tests/smoke_test_base.gd"

const Host = preload("res://scripts/csx_host.gd")

func _init() -> void:
	call_deferred("_run")

func _run() -> void:
	var host := Host.new()
	var foreground := Host.HostWindow.new(host)
	var background := Host.HostWindow.new(host)
	var filter := Host.HostInputFilter.new(host)
	filter.input_assignments = {
		"button:1": [{"device": "keyboard", "key": KEY_ESCAPE}],
		"button:2": [{"device": "keyboard", "key": KEY_CTRL}],
	}
	filter.open_filter(0, foreground)
	_send_key(KEY_ESCAPE, true)
	expect(filter.is_joy_button_pushing(2) != 0, "Cancel mask must sample XML button:1")
	expect(foreground.get_joy_button_pushed(2) == 1, "Escape must produce one positive cancel edge")
	expect(foreground.get_joy_button_pushed(2) == 0, "Holding Escape must not repeat")
	_send_key(KEY_ESCAPE, false)
	expect(foreground.get_joy_button_pushed(2) == 0, "Releasing Escape is not another press")
	_send_key(KEY_CTRL, true)
	expect(foreground.get_joy_button_pushed(2) == 0, "Ctrl must not masquerade as cancel")
	expect(foreground.get_joy_button_pushed(4) == 1, "Skip mask must sample XML button:2")
	_send_key(KEY_CTRL, false)
	var live_frame := RefCounted.new()
	host.queue_native_config_cancel(foreground.get_instance_id(), live_frame)
	expect(background.get_joy_button_pushed(2) == 0, "A background window must not take the modal cancel")
	expect(foreground.get_joy_button_pushed(2) == 1, "A quick Esc tap without held key must reach its window")
	expect(foreground.get_joy_button_pushed(2) == 0, "Captured cancel must be consumed once")
	host.queue_native_config_cancel(foreground.get_instance_id(), live_frame)
	live_frame = null
	expect(foreground.get_joy_button_pushed(2) == 0, "A popup that returned may not cancel its parent")
	live_frame = RefCounted.new()
	host.queue_native_config_cancel(foreground.get_instance_id(), live_frame)
	host.begin_command_scope("new-scene")
	expect(foreground.get_joy_button_pushed(2) == 0, "Cancel must not cross a command scope")
	filter.close_filter()
	print("PASS native cancel mask, scoped short tap, release, and Ctrl separation")
	quit(0)

func _send_key(key: Key, pressed: bool) -> void:
	var event := InputEventKey.new()
	event.keycode = key
	event.physical_keycode = key
	event.pressed = pressed
	Input.parse_input_event(event)
	Input.flush_buffered_events()
