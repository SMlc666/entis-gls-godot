extends SceneTree

const AdvPlayerScript = preload("res://scripts/adv_player.gd")


class SyntheticPlayback extends VideoStreamPlayback:
	var playing := false

	func _play() -> void:
		playing = true

	func _stop() -> void:
		playing = false

	func _is_playing() -> bool:
		return playing

	func _get_length() -> float:
		return 60.0

	func _get_playback_position() -> float:
		return 0.0

	func _seek(_time: float) -> void:
		pass

	func _set_paused(_paused: bool) -> void:
		pass

	func _is_paused() -> bool:
		return false

	func _get_audio_track_count() -> int:
		return 0

	func _get_texture() -> Texture2D:
		return null

	func _get_channels() -> int:
		return 0

	func _get_mix_rate() -> int:
		return 0

	func _update(_delta: float) -> void:
		pass


class SyntheticVideoStream extends VideoStream:
	func _instantiate_playback() -> VideoStreamPlayback:
		return SyntheticPlayback.new()


func _initialize() -> void:
	call_deferred("_run")


func _run() -> void:
	# Keep AdvPlayer detached so _ready() cannot start a game runtime. Attach
	# only its child player to the tree, then use a synthetic stream playback
	# whose _play/_stop state makes the active precondition deterministic.
	var player = AdvPlayerScript.new()
	player._build_video_player()
	var video_player: VideoStreamPlayer = player.video_player
	player.remove_child(video_player)
	root.add_child(video_player)
	var fallback_stream := SyntheticVideoStream.new()
	var stream_ref: WeakRef = weakref(fallback_stream)
	video_player.stream = fallback_stream
	video_player.visible = true
	video_player.play()
	fallback_stream = null
	if not video_player.is_playing():
		_fail("Synthetic fallback playback did not become active before shutdown")
		return

	player._shutdown_runtime_session()
	if video_player.stream != null:
		_fail("Terminal shutdown retained the OGV fallback stream")
		return
	if video_player.is_playing():
		_fail("Terminal shutdown left the fallback video player playing")
		return
	if video_player.visible:
		_fail("Terminal shutdown left the fallback video player visible")
		return

	# WeakRef release is useful evidence when Godot promptly drops the stream;
	# player state assertions above are authoritative if engine internals retain it.
	var stream_released := stream_ref.get_ref() == null

	player._shutdown_runtime_session()
	if video_player.stream != null or video_player.is_playing() or video_player.visible:
		_fail("Repeated terminal shutdown changed the cleared fallback state")
		return
	root.remove_child(video_player)
	video_player.free()
	player.free()
	if stream_released:
		print("PASS terminal shutdown stops, hides, and releases OGV fallback stream idempotently (WeakRef cleared)")
	else:
		print("PASS terminal shutdown stops, hides, and clears OGV fallback stream idempotently")
	quit(0)


func _fail(message: String) -> void:
	printerr("FAIL ", message)
	quit(1)
