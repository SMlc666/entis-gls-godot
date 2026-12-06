# SPDX-License-Identifier: GPL-3.0-or-later
extends RefCounted
## Experimental main-thread sink for the neutral PCM reader. This is not the
## application's default audio path. Phase is driven by source samples actually
## dequeued, not Godot's generator time (which includes underrun zero fill).

enum State { CLOSED, PRIMING, PLAYING, PAUSED, STARVED, ENDED, FAILED }
enum Submit { ACCEPTED, BACK_PRESSURE, STALE, FAILED }

class PrimedStream extends AudioStream:
	var factory: AudioStreamGenerator
	var playback: AudioStreamGeneratorPlayback
	var seconds: float

	func _instantiate_playback() -> AudioStreamPlayback:
		return playback

	func _get_length() -> float:
		return seconds

var state := State.CLOSED
var failure := ""
var generation := -1
var sample_rate := 0
var channels := 0
var end_exclusive := 0
var first_sample := 0
var submitted_until := 0
var consumed_until := 0
var underruns := 0
var _player: AudioStreamPlayer
var _stream: PrimedStream
var _playback: AudioStreamGeneratorPlayback
var _capacity := 0
var _seen_skips := 0
var _begun := false

# Caps only the transient main-thread float packet. The Godot ring has its
# own independently bounded capacity, and retains no old-generation data.
const MAX_TRANSFER_FRAMES := 2048


func configure(player: AudioStreamPlayer, epoch: int, rate: int, channels_count: int,
		start_frame: int, final_frame: int, ring_seconds: float = 0.25) -> bool:
	if player == null or epoch <= generation or rate < 8000 or rate > 192000 or channels_count not in [1, 2] or start_frame < 0 or final_frame < start_frame:
		return false
	if not is_finite(ring_seconds) or ring_seconds < 0.125 or ring_seconds > 0.5:
		return false
	close()
	generation = epoch
	_player = player
	sample_rate = rate
	channels = channels_count
	end_exclusive = final_frame
	first_sample = start_frame
	submitted_until = start_frame
	consumed_until = start_frame
	underruns = 0
	failure = ""
	_seen_skips = 0
	_begun = false
	_stream = PrimedStream.new()
	_stream.factory = AudioStreamGenerator.new()
	_stream.factory.mix_rate_mode = AudioStreamGenerator.MIX_RATE_CUSTOM
	_stream.factory.mix_rate = float(rate)
	_stream.factory.buffer_length = ring_seconds
	_playback = _stream.factory.instantiate_playback() as AudioStreamGeneratorPlayback
	if _playback == null:
		_set_failure("Generator did not create its expected playback")
		return false
	_stream.playback = _playback
	_stream.seconds = float(final_frame - start_frame) / float(rate)
	_capacity = _playback.get_frames_available()
	if _capacity < MAX_TRANSFER_FRAMES / 2 or _capacity > 131_072:
		_set_failure("Generator ring capacity is outside the supported bounds")
		return false
	state = State.PRIMING if final_frame > start_frame else State.ENDED
	return true


func submit_s16le(epoch: int, start_frame: int, pcm: PackedByteArray, pack := Callable()) -> int:
	if epoch != generation or state in [State.CLOSED, State.ENDED]:
		return Submit.STALE
	if state == State.FAILED or _playback == null:
		return Submit.FAILED
	var stride := channels * 2
	if start_frame != submitted_until or pcm.is_empty() or pcm.size() % stride != 0:
		_set_failure("PCM delivery was not a complete contiguous sample range")
		return Submit.FAILED
	@warning_ignore("integer_division")
	var count := pcm.size() / stride
	if count > MAX_TRANSFER_FRAMES or count > end_exclusive - submitted_until:
		_set_failure("PCM delivery exceeds the packet or remaining sample bounds")
		return Submit.FAILED
	if _playback.get_frames_available() < count:
		return Submit.BACK_PRESSURE
	# Pack only after admission. No extra float packet survives backpressure,
	# and the raw packet remains the independent sample-clock witness.
	var numbers := PackedVector2Array()
	if pack.is_valid():
		numbers = pack.call(pcm, channels)
		if numbers.size() != count:
			_set_failure("Native pack could not stage a complete audio upload")
			return Submit.FAILED
	else:
		if numbers.resize(count) != OK:
			_set_failure("Could not allocate a bounded audio upload")
			return Submit.FAILED
		for i in range(count):
			var left := float(pcm.decode_s16(i * stride)) / 32768.0
			var right := float(pcm.decode_s16(i * stride + 2)) / 32768.0 if channels == 2 else left
			numbers[i] = Vector2(left, right)
	if not _playback.push_buffer(numbers):
		return Submit.BACK_PRESSURE
	submitted_until += count
	return Submit.ACCEPTED


func buffered_frames() -> int:
	return maxi(0, _capacity - _playback.get_frames_available()) if _playback != null else 0


func accounted_ring_bytes() -> int:
	# Charge a wide Vector2 representation and two simultaneously live
	# packed upload blocks. The physical mixer/device owns other buffers.
	return _capacity * 16 + 2 * MAX_TRANSFER_FRAMES * (16 + channels * 2)


func _ready_to_run() -> bool:
	@warning_ignore("integer_division")
	var sufficient := mini(_capacity / 2, end_exclusive - consumed_until)
	return sufficient > 0 and buffered_frames() >= sufficient


func start_or_resume() -> bool:
	if state not in [State.PRIMING, State.STARVED, State.PAUSED] or not _ready_to_run():
		return false
	if not _begun:
		_player.stream = _stream
		_player.play()
		if _player.get_stream_playback() != _playback:
			_set_failure("AudioStreamPlayer rejected the primed generator playback")
			return false
		_begun = true
	_player.stream_paused = false
	state = State.PLAYING
	return true


func update() -> void:
	if not _begun or state != State.PLAYING:
		return
	consumed_until = maxi(consumed_until, mini(submitted_until, submitted_until - buffered_frames()))
	var current_skips := _playback.get_skips()
	if current_skips > _seen_skips and consumed_until < end_exclusive:
		underruns += current_skips - _seen_skips
		_seen_skips = current_skips
		state = State.STARVED
		_player.stream_paused = true
		return
	_seen_skips = maxi(_seen_skips, current_skips)
	if consumed_until == end_exclusive:
		state = State.ENDED
		_player.stop()


func pause() -> void:
	if state == State.PLAYING:
		update()
		if state == State.PLAYING:
			_player.stream_paused = true
			state = State.PAUSED


func close() -> void:
	if _player != null and _player.stream == _stream:
		_player.stop()
		_player.stream = null
	_player = null
	_playback = null
	_stream = null
	_capacity = 0
	_begun = false
	state = State.CLOSED


func _set_failure(message: String) -> void:
	failure = message
	if _player != null and _player.stream == _stream:
		_player.stop()
	state = State.FAILED
