extends "res://tests/smoke_test_base.gd"

const Host = preload("res://scripts/csx_host.gd")
const VM = preload("res://scripts/csx_vm.gd")
const Policy = preload("res://scripts/native_ui_modal.gd")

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
	var vm := VM.new(host)
	vm.data_vars = [{}, {}, {}, {}, {"value": foreground}]
	var config := VM.StackFrame.new("ConfigWindow::run")
	vm.call_stack = [config]
	var owner := foreground.get_instance_id()
	host.queue_native_modal_cancel(owner, config, Policy.WINDOW_INPUT, 2)
	expect(vm._dispatch_window_method(background, "GetJoyButtonPushed", [2]) == 0, "A background window must not take the modal cancel")
	expect(vm._dispatch_window_method(foreground, "GetJoyButtonPushed", [2]) == 1, "A quick Esc tap must reach the corresponding window poll")
	expect(vm._dispatch_window_method(foreground, "GetJoyButtonPushed", [2]) == 0, "Captured cancel must be consumed once")
	host.queue_native_modal_cancel(owner, config, Policy.WINDOW_INPUT, 2)
	host.begin_command_scope("new-scene")
	expect(vm._dispatch_window_method(foreground, "GetJoyButtonPushed", [2]) == 0, "Cancel must not cross a command scope")

	var popup := VM.StackFrame.new("ConfigWindow::voiceDetails")
	vm.call_stack = [config, popup]
	host.queue_native_modal_cancel(owner, popup, Policy.FILTER_INPUT, 5)
	expect(vm._dispatch_window_method(foreground, "GetJoyButtonPushed", [2]) == 0, "The parent's cancel poll must not consume the popup press")
	expect(vm._dispatch_input_filter_method(filter, "GetJoyButtonPushed", [5]) == 1, "The owning popup frame receives its press")
	expect(vm._dispatch_input_filter_method(filter, "GetJoyButtonPushed", [5]) == 0, "A consumed popup press must not repeat")
	host.queue_native_modal_cancel(owner, popup, Policy.FILTER_INPUT, 5)
	vm.call_stack.pop_back()
	popup = null
	expect(vm._dispatch_window_method(foreground, "GetJoyButtonPushed", [2]) == 0, "The returned popup cannot cancel its parent")

	var story_button := Host.HostSprite.new(1, host)
	var config_button := Host.HostSprite.new(2, host)
	var config_page := Host.HostSprite.new(3, host)
	config_page.fields["form_page_id"] = "ID_PAGE_CONFIG"
	foreground.add_sprite(1, story_button)
	foreground.add_sprite(2, config_page)
	config_page.add_sprite(3, config_button)
	expect(host.push_command("STALE_STORY", "", 0, 0, null, foreground, host.current_command_scope(), "", story_button), "Fixture must enqueue a stale background event")
	expect(host.push_command("FRONT_CONFIG", "", 0, 0, null, foreground, host.current_command_scope(), "", config_button), "Fixture must enqueue the foreground event")
	var receiver := VM.CsxInstance.new("WndSpriteCmd")
	expect(vm._dispatch_window_method(foreground, "GetCommand", [receiver]) == 1, "The foreground command must still be delivered")
	expect(receiver.get_field("strID") == "FRONT_CONFIG" and host.pending_command_count() == 0, "A background command accepted before modal entry must be discarded, not replayed")
	foreground.detach_all_sprites()
	vm.shutdown_runtime()
	host.shutdown_runtime()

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
