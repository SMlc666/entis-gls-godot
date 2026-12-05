# SPDX-License-Identifier: GPL-3.0-or-later
extends RefCounted
## Explicitly opted-in engine playback of the standalone PCM decoder. This
## controller never changes the default WAV MovieSprite path.

const Sink = preload("res://scripts/mei_pcm_generator.gd")
enum Phase { CLOSED, OPENING, BUFFERING, PLAYING, SUSPENDED, STARVED, ENDED, FAILED }
var phase := Phase.CLOSED
var fault := ""
var rate := 0
var channels := 0
var frames := 0
var epoch := 0
var committed_epoch := 0
var delivered_pcm_bytes := 0
var decoder_reserved_bytes := 0
var autoplay_when_ready := true
var sink := Sink.new()
var _reader: Object
var _retired_reader: Object
var _player: AudioStreamPlayer
var _request := 0
var _read_target := -1
var _packet: Dictionary = {}
var _suspended := false
var _authorized_initializers := false
var _on_pcm: Callable


func open_loose_file(player: AudioStreamPlayer, filename: String, qualified_initializers := false) -> bool:
	if phase != Phase.CLOSED or _retired_reader != null or player == null:
		return false
	if filename.begins_with("res://"):
		fault = "Project virtual media requires the engine FileAccess/WAV path."
		return false
	var ordinary := ProjectSettings.globalize_path(filename)
	if not ordinary.is_absolute_path() or ordinary.contains("://"):
		fault = "Use the legacy FileAccess/WAV path for virtual media."
		return false
	var directory := DirAccess.open(ordinary.get_base_dir())
	if directory == null or not directory.file_exists(ordinary.get_file()):
		fault = "Use the legacy FileAccess/WAV path for packed media."
		return false
	if not ClassDB.class_exists("YzkMeiPcmReader"):
		fault = "The experimental native PCM reader is unavailable."
		return false
	_reader = ClassDB.instantiate("YzkMeiPcmReader")
	if _reader == null:
		fault = "The experimental native PCM reader could not be allocated."
		return false
	_request = int(_reader.call("queue_open", ordinary))
	if _request <= 0:
		_set_failure("Could not queue the native audio file.")
		return false
	_begin_opening(player, qualified_initializers)
	return true


func open_prepared(player: AudioStreamPlayer, native: Dictionary, qualified_initializers := false) -> bool:
	if phase != Phase.CLOSED or _retired_reader != null or player == null or not native.get("ok", false):
		return false
	_reader = native["reader"]
	_request = int(native["request"])
	if _reader == null or _request <= 0:
		return false
	_begin_opening(player, qualified_initializers)
	return true


func _begin_opening(player: AudioStreamPlayer, qualified_initializers: bool) -> void:
	_player = player
	_authorized_initializers = qualified_initializers
	_suspended = false
	delivered_pcm_bytes = 0
	decoder_reserved_bytes = 0
	phase = Phase.OPENING


func can_commit_prepared() -> bool:
	return phase in [Phase.BUFFERING, Phase.STARVED] and sink._ready_to_run()


func commit_prepared() -> bool:
	if phase not in [Phase.BUFFERING, Phase.STARVED] or not sink.start_or_resume():
		return false
	committed_epoch = epoch
	phase = Phase.PLAYING
	return true


func request_seek(target: int) -> bool:
	if _reader == null or not phase in [Phase.BUFFERING, Phase.PLAYING, Phase.STARVED, Phase.ENDED] or target < 0 or target > frames:
		return false
	_reader.call("cancel")
	_request = 0
	_packet = {}
	return _prepare_epoch(target)


func _prepare_epoch(target: int) -> bool:
	epoch += 1
	if not sink.configure(_player, epoch, rate, channels, target, frames):
		_set_failure(sink.failure)
		return false
	if target == frames:
		committed_epoch = epoch
		phase = Phase.ENDED
		_read_target = -1
		return true
	_read_target = target
	phase = Phase.BUFFERING
	return true


func tick(allow_refill: bool = true) -> void:
	if _retired_reader != null and _retired_reader.call("is_idle"):
		_retired_reader = null
	if _reader == null or _suspended or phase in [Phase.CLOSED, Phase.FAILED, Phase.ENDED]:
		return
	if phase == Phase.OPENING:
		var opened: Dictionary = _reader.call("poll", _request)
		if opened["status"] == "pending":
			return
		if opened["status"] != "opened":
			_set_failure(str(opened.get("error", "native open failed")))
			return
		_request = 0
		rate = int(opened["sample_rate"])
		channels = int(opened["channels"])
		frames = int(opened["frames"])
		decoder_reserved_bytes = int(opened["reserved_bytes"])
		if not _prepare_epoch(0):
			return

	sink.update()
	match sink.state:
		Sink.State.ENDED:
			phase = Phase.ENDED
			return
		Sink.State.STARVED:
			phase = Phase.STARVED
		Sink.State.FAILED:
			_set_failure(sink.failure)
			return
	if not allow_refill:
		return
	if _request > 0:
		var result: Dictionary = _reader.call("poll", _request)
		if result["status"] != "pending":
			_request = 0
			var status := str(result["status"])
			if status == "error":
				_set_failure(str(result.get("error", "native PCM failed")))
				return
			if int(result.get("epoch", -1)) != epoch:
				return # Late data never enters this epoch's engine ring.
			match status:
				"samples":
					_packet = result
				"end":
					if sink.submitted_until != frames:
						_set_failure("PCM source ended before its declared sample count")
						return
				"progress":
					pass
				_:
					_set_failure("Native PCM stopped unexpectedly: " + status)
					return
	if not _packet.is_empty():
		var raw: PackedByteArray = _packet["pcm"]
		var first := int(_packet["first_frame"])
		match sink.submit_s16le(epoch, first, raw, Callable(_reader, "pack_pcm16_stereo")):
			Sink.Submit.ACCEPTED:
				delivered_pcm_bytes += raw.size()
				if _on_pcm.is_valid():
					_on_pcm.call(epoch, first, raw)
				_packet = {}
			Sink.Submit.BACK_PRESSURE:
				pass
			_:
				_set_failure(sink.failure)
				return
	if autoplay_when_ready:
		commit_prepared()
	if _request == 0 and _packet.is_empty() and sink.submitted_until < frames:
		# Leave backpressure visible. A second block never waits out of sight
		# while the first one is outstanding in the bridge or engine ring.
		_request = int(_reader.call("queue_read", epoch, _read_target, _authorized_initializers, Sink.MAX_TRANSFER_FRAMES))
		if _request < 0:
			_set_failure("Native PCM does not accept this request")
			return
		if _request > 0:
			_read_target = -1


func pause_application() -> void:
	if _suspended:
		return
	_suspended = true
	sink.pause()


func resume_application() -> void:
	if not _suspended:
		return
	_suspended = false
	if sink.state == Sink.State.PAUSED:
		phase = Phase.BUFFERING


func media_seconds() -> float:
	return float(sink.consumed_until) / float(rate) if rate > 0 else 0.0


func close() -> void:
	sink.close()
	_packet = {}
	_request = 0
	if _reader != null:
		_reader.call("cancel")
		if not _reader.call("is_idle"):
			_retired_reader = _reader
	_reader = null
	_player = null
	phase = Phase.CLOSED


func retirement_pending() -> bool:
	return _retired_reader != null


func finish_retirement() -> void:
	# The native destructor joins its last cancelable chunk; only use when
	# a synchronous ABI operation must fall back, or at terminal teardown.
	_retired_reader = null


func _set_failure(reason: String) -> void:
	close()
	phase = Phase.FAILED
	fault = reason
