extends SceneTree

class PlayerHarness extends "res://scripts/adv_player.gd":
	func _ready() -> void:
		_build_mei_player()
		set_process(false)


func _initialize() -> void:
	_run.call_deferred()


func _fail(message: String, player: PlayerHarness) -> void:
	player.free()
	printerr(message)
	quit(1)


func _run() -> void:
	var args := OS.get_cmdline_user_args()
	if args.size() != 1 or not ClassDB.class_exists("YzkCodec"):
		printerr("Pass the original opening.mei to the native MEI worker smoke")
		quit(2)
		return
	var player := PlayerHarness.new()
	root.add_child(player)
	player.mei_movie_audio_clock_enabled = false
	# Loop + no-skip + forced filter. Always drive in the SceneTree owner.
	if not player._start_native_mei_movie(args[0], 0x0807):
		_fail("Failed to start MEI", player)
		return
	if player._mei_background_generation <= 0:
		_fail("Playback did not send the initial group to the real worker", player)
		return
	var start := Time.get_ticks_usec()
	player._process_mei_movie(player.mei_movie_frame_duration * 6.1)
	var initial_tick := Time.get_ticks_usec() - start
	var tick_max := initial_tick
	var deadline := Time.get_ticks_msec() + 5000
	while player.mei_movie_displayed_index == 0 and Time.get_ticks_msec() < deadline:
		await create_timer(0.001).timeout
		start = Time.get_ticks_usec()
		player._process_mei_movie(0.0)
		tick_max = maxi(tick_max, Time.get_ticks_usec() - start)
	if player.mei_movie_displayed_index != 1 or not player.mei_movie_active:
		_fail("No-skip clock did not display exactly one queued picture", player)
		return

	# Application suspension freezes presentation and the owned audio clock
	# regardless of carried playback debt and invalidates any old prefetch.
	player.notification(Node.NOTIFICATION_APPLICATION_PAUSED)
	if not player.mei_audio_player.stream_paused:
		_fail("Application pause did not freeze the media-owned audio stream", player)
		return
	player._process_mei_movie(2.0)
	if player.mei_movie_displayed_index != 1 or player._mei_background_generation != 0:
		_fail("Application pause advanced or retained stale Media work", player)
		return
	player.notification(Node.NOTIFICATION_APPLICATION_RESUMED)
	if player.mei_audio_player.stream_paused:
		_fail("Application resume did not restore the paused audio owner", player)
		return

	# Original native API still reports real synchronous completion, even
	# after a frame group has begun prefetching.
	if not player._on_movie_seek_requested(4) or player.mei_movie_displayed_index != 4:
		_fail("Explicit seek returned before installing the requested image", player)
		return
	player.mei_movie_loop_start_frame = 1
	player._advance_mei_rewind(player._new_mei_tick_budget())
	if player.mei_movie_audio_clock_frame != 4:
		_fail("Rewind committed before the worker returned a picture", player)
		return
	player.mei_movie_loop_start_frame = 4
	player._advance_mei_rewind(player._new_mei_tick_budget())
	deadline = Time.get_ticks_msec() + 5000
	while player._mei_background_rewind >= 0 and Time.get_ticks_msec() < deadline:
		await create_timer(0.001).timeout
		player._process_mei_movie(0.0)
		if player.mei_movie_displayed_index != 4:
			_fail("Superseded rewind published its old image", player)
			return
	if not player.mei_movie_active or player._mei_background_rewind >= 0 or player.mei_movie_audio_clock_frame != 4:
		_fail("Replacement rewind did not commit image and audio position together", player)
		return
	var expected := player._mei_frame_position_seconds(4)
	var reported := player.mei_audio_player.get_playback_position()
	if absf(expected - reported) > 0.2:
		_fail("Audio was not restarted at the completed rewind callback's target", player)
		return

	# Close invalidates generations and releases visible state immediately,
	# even if one native frame was already executing on the worker.
	player._close_native_mei_movie()
	if player.mei_movie_active or player.mei_movie_codec != null or player.mei_audio_player.stream != null or player.mei_video_rect.texture != null:
		_fail("Close left the displayed session or packed audio live", player)
		return
	deadline = Time.get_ticks_msec() + 5000
	while player._mei_retiring_codec != null and Time.get_ticks_msec() < deadline:
		await create_timer(0.001).timeout
		player._run_runtime_frame(0.0, Time.get_ticks_usec())
	if player._mei_retiring_codec != null:
		_fail("Worker did not finish after close cancellation", player)
		return
	print("MEI background playback PASS initial_tick_us=%d poll_upload_max_us=%d" % [initial_tick, tick_max])
	player.free()
	# Let AudioServer retire its last asynchronous mixer reference.
	await create_timer(0.1).timeout
	quit(0)
