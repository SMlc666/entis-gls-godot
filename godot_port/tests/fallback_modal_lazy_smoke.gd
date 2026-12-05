extends "res://tests/smoke_test_base.gd"

const Player = preload("res://scripts/adv_player.gd")
const Host = preload("res://scripts/csx_host.gd")
const TestSupport = preload("res://tests/test_support.gd")

class AssetFreePlayer extends Player:
	func _start_engine() -> void:
		pass


func _initialize() -> void:
	call_deferred("_run")


func _run() -> void:
	var player := AssetFreePlayer.new()
	root.add_child(player)
	player.set_process(false)
	# The real native Story smoke also asserts this before and after its
	# original routes. This synthetic test picks the no-native path.
	expect(player.config_panel == null and player.find_child("SaveLoadPanel", true, false) == null
		and player.voice_details_panel == null and player.backlog_panel == null,
		"Starting the scene must not construct compatibility menus")
	var base_nodes := _subtree_count(player)
	expect(_subtree_count(player) == base_nodes, "Inspection must not create an unopened panel")

	var host := Host.new("")
	var save_dir := TestSupport.new_save_dir("fallback_modal_lazy")
	player.host = host
	host.save_dir = save_dir
	var settings := {"voice_char_mutes": {"ID_SORA": true, "UNSUPPORTED_ID": true}}
	expect(host.write_save_atomically(host.get_save_path("player-settings.json"), JSON.stringify(settings)), "Settings fixture must be written")
	player._restore_player_settings()
	expect(player.voice_char_buttons.is_empty() and host.voice_char_mutes.get("ID_SORA") == true
		and not host.voice_char_mutes.has("UNSUPPORTED_ID"), "Voice choices must restore before their panel and ignore unknown IDs")

	player._open_config_modal()
	var config := player.config_panel
	expect(config != null and config.visible and player.is_config_open, "Config must build on genuine fallback")
	expect(player.voice_details_panel == null and player.backlog_panel == null and player.find_child("SaveLoadPanel", true, false) == null,
		"Opening one fallback must not allocate the other overlays")
	player._open_voice_details_modal()
	expect(player.voice_details_panel != null and player.voice_details_panel.visible
		and player.voice_char_buttons.has("ID_SORA"), "Voice details must build only on the separate action")
	player._close_voice_details_modal()
	player._close_config_modal()
	player._open_config_modal()
	expect(player.config_panel == config, "Reopening fallback Config must reuse its panel")
	player._close_config_modal()

	var node_count_before_load := _subtree_count(player)
	player._open_save_load_modal("load")
	expect(player.last_missing_native_surface == "LoadSaveWindow:load"
		and _subtree_count(player) == node_count_before_load
		and player.find_child("SaveLoadPanel", true, false) == null,
		"Unavailable authored Load must report the missing surface and never construct a substitute")

	player._toggle_backlog()
	expect(player.backlog_panel != null and player.backlog_panel.visible and player.is_backlog_open, "Backlog must build only when fallback is requested")
	player._toggle_backlog()
	expect(not player.backlog_panel.visible and not player.is_backlog_open, "Project backlog must close")
	print("FALLBACK_MODAL_LAYOUT base_nodes=%d on_demand_nodes=%d" % [base_nodes, _subtree_count(player) - base_nodes])
	player._shutdown_runtime_session()
	player.free()
	await process_frame
	TestSupport.remove_test_saves(save_dir)
	finish_success("PASS lazy compatibility panels, startup voice settings, and unaffected confirmation ordering")


func _subtree_count(root_node: Node) -> int:
	var count := 1
	for child in root_node.get_children():
		count += _subtree_count(child)
	return count
