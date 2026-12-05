# SPDX-License-Identifier: GPL-3.0-or-later
extends SceneTree

const Host = preload("res://scripts/csx_host.gd")
const VM = preload("res://scripts/csx_vm.gd")
const Support = preload("res://tests/test_support.gd")
const PCM = preload("res://scripts/mei_pcm_playback_preview.gd")

var failures: Array[String] = []


func _initialize() -> void:
	_run.call_deferred()


func _check(ok: bool, message: String) -> void:
	if not ok:
		failures.append(message)
		printerr("FAIL ", message)


func _in_stack(vm: VM, name: String) -> bool:
	for frame: Variant in vm.call_stack:
		if frame.name == name:
			return true
	return false


func _wait_movie(player: Node) -> bool:
	var deadline := Time.get_ticks_msec() + 30000
	while Time.get_ticks_msec() < deadline:
		await process_frame
		if player.vm != null and _in_stack(player.vm, "Title") and _in_stack(player.vm, "GetCommand"):
			return player.vm.start_entry("PlayMovie", ["opening.mei"])
	return false


func _observe_audio_lifetime(speaker: AudioStreamPlayer, media: Array[WeakRef]) -> void:
	if speaker.stream != null:
		media.append(weakref(speaker.stream))
	if speaker.has_stream_playback():
		media.append(weakref(speaker.get_stream_playback()))


func _live_audio_objects(media: Array[WeakRef]) -> Array[String]:
	var objects: Array[String] = []
	for ref: WeakRef in media:
		var object: Object = ref.get_ref()
		if object != null:
			objects.append("%s:%d" % [object.get_class(), object.get_instance_id()])
	return objects


func _check_live(game: String, enabled: bool, full: bool, force_no_skip := false) -> Dictionary:
	var player: Node = load("res://scenes/adv_player.tscn").instantiate()
	var initially_off: bool = not player.mei_stream_pcm16_enabled
	_check(initially_off, "experimental generator must default off")
	player.mei_stream_pcm16_enabled = enabled
	player.game_dir = game
	player.start_in_title = true
	var saves := Support.configure_player_saves(player, "native_mei_advplayer_stream")
	root.add_child(player)
	_check(await _wait_movie(player), "original Title starts original PlayMovie entry")
	if force_no_skip and player.host != null:
		if enabled:
			var original_transport: Callable = player.host.movie_background_transport_provider
			player.host.movie_background_transport_provider = func(ticket: Host.MovieTransportTicket):
				if ticket.kind == Host.MovieTransportTicket.Kind.PLAY:
					ticket.mode |= player.MEI_PLAY_FLAG_NO_SKIP_FRAME
				return original_transport.call(ticket)
		else:
			player.host.movie_requested.disconnect(player._on_movie_requested)
			player.host.movie_requested.connect(func(path, mode, rewind, ending, repeat, owner):
				player._on_movie_requested(path, mode | player.MEI_PLAY_FLAG_NO_SKIP_FRAME, rewind, ending, repeat, owner))
	var scheduled := false
	var began := Time.get_ticks_usec()
	var deadline := began + 20000000
	while not player.mei_movie_active and Time.get_ticks_usec() < deadline:
		await process_frame
		if player.vm != null and player.vm._pending_movie_open != null and not player.vm._pending_movie_open.resolved:
			scheduled = true
			_check(player.mei_audio_player.stream == null, "deferred OpenMovie cannot publish playing audio")
	_check(scheduled and player.mei_movie_active, "real authored PlayMovie must activate after a deferred OpenMovie")
	var started := Time.get_ticks_usec()
	var flags: int = player.mei_movie_play_flags
	var no_skip: bool = player.mei_movie_no_skip_frame
	_check(not force_no_skip or no_skip, "the controlled original PlayMovie invocation applies native NoSkip")
	var first_rgba: PackedByteArray = player.mei_movie_image.get_data() if player.mei_movie_image != null else PackedByteArray()
	var first_hash := HashingContext.new()
	first_hash.start(HashingContext.HASH_SHA256)
	first_hash.update(first_rgba)
	var stream: PCM = player._mei_stream_audio
	var legacy_pcm_bytes := int(player.mei_movie_decoded.get("audio_data", PackedByteArray()).size())
	var legacy_duration: float = player.mei_audio_player.stream.get_length() if player.mei_audio_player.stream is AudioStreamWAV else -1.0
	var started_stream := stream != null
	var got_detached_wav := player.mei_audio_player.stream is AudioStreamWAV
	var observed_audio: Array[WeakRef] = []
	for child: Node in player.get_children():
		if child is AudioStreamPlayer:
			_observe_audio_lifetime(child, observed_audio)
	_check(started_stream == enabled and got_detached_wav != enabled, "only explicit opt-in uses bounded generator on the authored loose file")
	_check(player._native_cursor_mouse_mode == Input.MOUSE_MODE_HIDDEN, "authored PlayMovie retains the cursor contract")
	if stream != null:
		_check(stream.phase == PCM.Phase.PLAYING and stream.decoder_reserved_bytes > 0 and stream.sink.accounted_ring_bytes() > 0, "real mixer consumes a preprimed, budgeted streaming source")
		_check(int(player.mei_movie_decoded["audio_data"].size()) == 0, "stream must not allocate aggregate PCM upfront")
	var previous: int = player.mei_movie_displayed_index
	var maximum_jump := 0
	var skipped := 0
	var displays := 1
	var lag_samples: Array[float] = []
	var playback_deadline := Time.get_ticks_msec() + (145000 if full else 700)
	var last_tick := Time.get_ticks_usec()
	if full:
		# We replaced the top-level title entry with PlayMovie. Its normal
		# completion otherwise asks the application to quit before this
		# test can assert results. Keep the exact media scheduler, then
		# finish the real script continuation separately below.
		player.set_process(false)
	while player.mei_movie_active and Time.get_ticks_msec() < playback_deadline:
		await process_frame
		if full:
			var now := Time.get_ticks_usec()
			player._reap_mei_stream()
			player._process_mei_movie(float(now - last_tick) / 1000000.0)
			last_tick = now
		var index: int = player.mei_movie_displayed_index
		if index > previous:
			displays += 1
			maximum_jump = maxi(maximum_jump, index - previous)
			skipped += index - previous - 1
			previous = index
		if stream != null and player.mei_movie_active:
			lag_samples.append((stream.media_seconds() - player._mei_frame_position_seconds(index)) * 1000.0)
		elif full and player.mei_movie_active and player.mei_audio_player.playing:
			var legacy_seconds: float = player.mei_audio_player.get_playback_position()
			legacy_seconds += AudioServer.get_time_since_last_mix() - AudioServer.get_output_latency()
			lag_samples.append((legacy_seconds - player._mei_frame_position_seconds(index)) * 1000.0)
	_check(displays > 2 and (not no_skip or maximum_jump == 1), "real pixels progress; authored NoSkip cannot jump displayed indexes")
	var retired_seek_us := -1
	var seek_dispatch_us := -1
	var seek_max_tick_us := -1
	var seek_pcm_streamed := false
	var consumed_samples_at_terminal := stream.sink.consumed_until if stream != null else -1
	var playback_underruns := stream.sink.underruns if stream != null else -1
	if stream != null and not full:
		player.notification(Node.NOTIFICATION_APPLICATION_PAUSED)
		var at_pause: int = stream.sink.consumed_until
		var frame_at_pause: int = player.mei_movie_displayed_index
		await create_timer(0.22).timeout
		_check(stream.sink.consumed_until == at_pause and player.mei_movie_displayed_index == frame_at_pause, "app suspend freezes the selected image and source-sample clock")
		player.notification(Node.NOTIFICATION_APPLICATION_RESUMED)
		deadline = Time.get_ticks_usec() + 2000000
		while stream.sink.consumed_until <= at_pause and Time.get_ticks_usec() < deadline:
			await process_frame
		_check(stream.sink.consumed_until > at_pause, "resume continues the same PCM epoch")
		# These authored resources don't call SeekFrame during the opening.
		# Exercise the actual member/continuation without editing the game script.
		var owner: Host.HostSprite = player.host.movie_owner_ref.get_ref()
		player.set_process(false)
		var old_frame: int = player.mei_movie_displayed_index
		var old_budget: int = player._mei_stream_extra_bytes
		player._mei_stream_extra_bytes = 256 * 1024 * 1024
		var refused := owner.begin_background_movie_seek(1200, player.vm.ip)
		_check(refused != null and not refused.resolved, "budget rejection still owns a real VM continuation")
		deadline = Time.get_ticks_usec() + 8_000_000
		while refused != null and not refused.resolved and Time.get_ticks_usec() < deadline:
			player._advance_mei_pcm_transport()
			await process_frame
		_check(refused != null and refused.resolved and refused.status == 1 and player.mei_movie_displayed_index == old_frame and player._mei_stream_audio == stream, "budget failure returns native status 1 once without discarding old ring or picture")
		player._mei_stream_extra_bytes = old_budget

		# Retire a real staged reader by ending its authored scope. Its late
		# PCM and picture must never steal the old timeline.
		player.host.begin_command_scope("test:retire-stream-seek")
		var stale := owner.begin_background_movie_seek(1100, player.vm.ip)
		deadline = Time.get_ticks_usec() + 2_000_000
		var saw_staged_reader := false
		while stale != null and not stale.resolved and Time.get_ticks_usec() < deadline:
			player._advance_mei_pcm_transport()
			var job = player._mei_pcm_transport
			if job != null and job.audio != null and job.audio != stream:
				saw_staged_reader = true
				break
			await process_frame
		_check(saw_staged_reader, "stale test acquires a bounded native reader")
		player.host.begin_command_scope("test:replace-stream-seek")
		player._advance_mei_pcm_transport()
		_check(stale != null and stale.resolved and stale.status == 1 and player._mei_stream_audio == stream and player.mei_movie_displayed_index == old_frame,
			"cancel returns the old picture and its original streaming ring")
		var dispatch := Time.get_ticks_usec()
		var seek := owner.begin_background_movie_seek(1600, player.vm.ip)
		seek_dispatch_us = Time.get_ticks_usec() - dispatch
		_check(seek != null and not seek.resolved and player._mei_stream_audio == stream, "late seek leaves the old audio owner in place until exact PCM and picture are ready")
		if seek != null:
			var seek_began := Time.get_ticks_usec()
			deadline = seek_began + 8_000_000
			while not seek.resolved and Time.get_ticks_usec() < deadline:
				var tick := Time.get_ticks_usec()
				player._reap_mei_stream()
				player._advance_mei_pcm_transport()
				seek_max_tick_us = maxi(seek_max_tick_us, Time.get_ticks_usec() - tick)
				await process_frame
			retired_seek_us = Time.get_ticks_usec() - seek_began
			_check(seek.resolved and seek.status == 0 and player.mei_movie_displayed_index == 1600 and player.host.movie_decoder_cursor == 1600, "cooperative worker commits exact selected image and original status")
			var replacement: PCM = player._mei_stream_audio
			seek_pcm_streamed = replacement != null and replacement != stream \
				and player.mei_audio_player.stream != null and player.mei_audio_player.stream == replacement.sink._stream
			_check(seek_pcm_streamed and player.mei_movie_decoded.get("audio_data", PackedByteArray()).is_empty(),
				"late seek keeps bounded PCM and never replaces it with a WAV")
			_observe_audio_lifetime(player.mei_audio_player, observed_audio)
		owner = null
	elif full:
		_check(not player.mei_movie_active and previous == 2519, "natural EOF reaches the last stored opening image before the authored continuation")
		if enabled:
			_check(stream != null and stream.sink.consumed_until == 5556600, "natural EOF drains all known opening PCM samples")
		else:
			_check(legacy_pcm_bytes == 22226400 and absf(legacy_duration - 126.0) < 0.001,
				"legacy WAV is the complete studio PCM clip, independent of physical mixer timing")
	lag_samples.sort()
	var stats := {
		"experimental": enabled, "flags": flags, "no_skip": no_skip, "test_override_no_skip": force_no_skip, "startup_us": started - began,
		"first_rgba_sha256": first_hash.finish().hex_encode(), "displayed_indexes": displays,
		"skipped_before_terminal": skipped, "max_index_step": maximum_jump,
		"source_av_lag_p95_ms": lag_samples[floori(0.95 * (lag_samples.size() - 1))] if not lag_samples.is_empty() else 0.0,
		"source_av_lag_max_ms": lag_samples.back() if not lag_samples.is_empty() else 0.0,
		"consumed_samples": consumed_samples_at_terminal, "ring_underruns": playback_underruns,
		"legacy_pcm_bytes": legacy_pcm_bytes, "legacy_wav_duration": legacy_duration,
		"late_seek_dispatch_us": seek_dispatch_us, "late_seek_poll_us": retired_seek_us, "late_seek_max_tick_us": seek_max_tick_us,
		"late_seek_pcm_streamed": seek_pcm_streamed
	}
	print(JSON.stringify(stats))
	player.set_process(false)
	if player.mei_movie_active:
		player._finish_mei_movie()
	deadline = Time.get_ticks_usec() + 500000
	while Time.get_ticks_usec() < deadline and player._native_cursor_mouse_mode != Input.MOUSE_MODE_VISIBLE:
		player.runtime_kernel.run_slice(player.vm, player.host, Time.get_ticks_usec(), 500, false)
		player._sync_native_cursor_visibility()
		await process_frame
	_check(player._native_cursor_mouse_mode == Input.MOUSE_MODE_VISIBLE, "authored PlayMovie restores visible cursor after stop")
	player._shutdown_runtime_session()
	_check(player.mei_audio_player.stream == null and player._mei_retiring_stream == null and player._mei_retiring_transport_pcm == null and player.mei_movie_codec == null, "shutdown safely drains workers and clears all actual audio/video owners")
	stream = null
	player.queue_free()
	await process_frame
	# Engine stop releases a playback on a subsequent server mix. Verify
	# resource/active-playback destruction rather than quitting mid-mix.
	var teardown_begin := Time.get_ticks_usec()
	# Previous title audio can already be on AudioServer's fade-out queue
	# without being the current stream on a player. Give those independent
	# mixer objects time to retire as well as the directly witnessed owners.
	await create_timer(0.15).timeout
	while not _live_audio_objects(observed_audio).is_empty() and Time.get_ticks_usec() < teardown_begin + 700000:
		await create_timer(0.01).timeout
	var outstanding := _live_audio_objects(observed_audio)
	_check(outstanding.is_empty(), "audio stream/playback ownership survives teardown: " + str(outstanding))
	print("test audio release after ", Time.get_ticks_usec() - teardown_begin, " us; outstanding=", outstanding)
	_check(Support.remove_test_saves(saves), "remove only this test's issued save path")
	return stats


func _run() -> void:
	var args := OS.get_cmdline_user_args()
	var game := Support.resolve_game_dir(args)
	if game.is_empty():
		printerr("Pass the original read-only game directory.")
		quit(2)
		return
	if args.has("--full-wav"):
		await _check_live(game, false, true, args.has("--noskip"))
	elif args.has("--full"):
		await _check_live(game, true, true, args.has("--noskip"))
	elif args.has("--noskip"):
		await _check_live(game, true, false, true)
	else:
		var legacy := await _check_live(game, false, false)
		var experimental := await _check_live(game, true, false)
		_check(legacy["first_rgba_sha256"] == experimental["first_rgba_sha256"] and legacy["flags"] == experimental["flags"], "developer switch leaves first original frame and authored play flags unchanged")
	quit(int(not failures.is_empty()))
