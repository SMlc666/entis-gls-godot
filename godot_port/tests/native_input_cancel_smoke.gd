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
		"button:5": [{"device": "keyboard", "key": KEY_Q}],
	}
	filter.open_filter(0, foreground)
	_send_key(KEY_Q, true)
	expect(filter.is_joy_button_pushing(5) != 0, "InputFilter 5 must sample the original XML button:5")
	expect(filter.get_joy_button_pushed(5) == 1, "The original Q shortcut must continue to work")
	expect(filter.get_joy_button_pushed(5) == 0, "Holding Q must not repeat")
	_send_key(KEY_Q, false)
	expect(filter.get_joy_button_pushed(5) == 0, "Releasing Q is not another press")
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
	var popup_frame := RefCounted.new()
	var unrelated_frame := RefCounted.new()
	host.queue_native_config_cancel(foreground.get_instance_id(), popup_frame, true)
	expect(foreground.get_joy_button_pushed(2) == 0, "The parent's cancel poll must not consume the popup press")
	expect(not host.consume_native_voice_details_cancel(unrelated_frame), "Only the original popup frame may take the press")
	expect(host.consume_native_voice_details_cancel(popup_frame), "The owning popup frame receives its press")
	expect(not host.consume_native_voice_details_cancel(popup_frame), "A consumed popup press must not repeat")
	filter.close_filter()
	print("PASS original InputFilter index and scoped native cancel short tap")
	quit(0)

func _send_key(key: Key, pressed: bool) -> void:
	var event := InputEventKey.new()
	event.keycode = key
	event.physical_keycode = key
	event.pressed = pressed
	Input.parse_input_event(event)
	Input.flush_buffered_events()
