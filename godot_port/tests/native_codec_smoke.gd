extends SceneTree

const AUDIO_RATE := 8000
const MOVIE_WIDTH := 16
const MOVIE_HEIGHT := 16

func _initialize() -> void:
	if not ClassDB.class_exists("YzkCodec"):
		printerr("FAIL native GDExtension must register YzkCodec")
		quit(1)
		return
	var codec: Object = ClassDB.instantiate("YzkCodec")
	if codec == null or not codec.has_method("decode_erisan"):
		printerr("FAIL YzkCodec must expose decode_erisan to GDScript")
		quit(1)
		return
	var result: Variant = codec.call("decode_erisan", PackedByteArray(), 1)
	if not result is Dictionary or result.get("ok", true) or int(result.get("code", 0)) != -1:
		printerr("FAIL native codec must reject empty input before decoding")
		quit(1)
		return
	for method_name: String in ["decode_eri", "decode_mio", "decode_mei"]:
		if not codec.has_method(method_name):
			printerr("FAIL YzkCodec must expose %s to GDScript" % method_name)
			quit(1)
			return
		var decode_result: Variant = codec.call(method_name, PackedByteArray())
		if not decode_result is Dictionary or decode_result.get("ok", true):
			printerr("FAIL native %s must reject empty input before decoding" % method_name)
			quit(1)
			return
	if not _exercise_valid_media(codec):
		quit(1)
		return
	print("PASS GDExtension generated ERI pixels, MIO chunk PCM and MEI I/P/B and filter propagation")
	quit(0)


func _exercise_valid_media(codec: Object) -> bool:
	# These are small, independently generated streams, not game or SDK
	# assets. Expected output comes from their literal silence/flat colors.
	var image := _container("Entis Rasterized Image",
		_section("ImageInf", _image_info(2, 2, false)),
		_section("ImageFrm", PackedByteArray([8, 0, 0, 8]) + _bit_bytes("00" + _gamma(4))))
	var decoded_image: Dictionary = codec.call("decode_eri", image)
	if not decoded_image.get("ok", false) or decoded_image["width"] != 2 or decoded_image["height"] != 2 or decoded_image["data"] != _rgba(2, 2, 0):
		printerr("FAIL generated 2x2 Gray8 ERI: ", decoded_image.get("error", "pixel mismatch"))
		return false

	# Start two independent Huffman chunks, each encoding four PCM16 samples
	# (eight zero deltas). A length-coded zero run fills both byte planes.
	var chunk := _section("SoundStm", PackedByteArray([1, 1, 0, 0]) +
		_words([4]) + _bit_bytes("00000000" + _gamma(8)))
	var sound := _section("SoundInf", _words([0x00020100, 0x03020000, 0xfffffffc, 1, AUDIO_RATE, 2, 0, 8, 0, 16]))
	var silence := PackedByteArray()
	silence.resize(16)
	var audio := _container("Music Interleaved and Orthogonal", sound, chunk + chunk)
	var decoded_audio: Dictionary = codec.call("decode_mio", audio)
	if not decoded_audio.get("ok", false) or decoded_audio["channels"] != 1 or decoded_audio["sample_rate"] != AUDIO_RATE or decoded_audio["bits_per_sample"] != 16 or decoded_audio["data"] != silence:
		printerr("FAIL generated two-chunk MIO: ", decoded_audio.get("error", "PCM mismatch"))
		return false

	var movie := _container("Moving Entis Image",
		_section("FileHdr", _words([0x00020100, 0, 0, 3, 120])) +
		_section("ImageInf", _image_info(MOVIE_WIDTH, MOVIE_HEIGHT, true)) + sound,
		_section("ImageFrm", _movie_frame(0, 0)) +
		_section("DiffeFrm", _movie_frame(3, 2)) +
		_section("DiffeFrm", _movie_frame(1, 1)) + chunk + chunk)
	var opened: Dictionary = codec.call("decode_mei", movie)
	var black := _rgba(MOVIE_WIDTH, MOVIE_HEIGHT, 0)
	if not opened.get("ok", false) or opened["frame_record_count"] != 3 or opened["audio_data"] != silence or not opened["first_frame_decoded"] or opened["first_frame_rgba"] != black:
		printerr("FAIL generated MEI open: ", opened.get("error", "frame/PCM mismatch"),
			" (video status: ", opened.get("video_error", "unavailable"), ")")
		return false
	var frame_i: Dictionary = codec.call("decode_mei_i_frame", movie, 0)
	var previous := _rgba(MOVIE_WIDTH, MOVIE_HEIGHT, 22)
	var next := _rgba(MOVIE_WIDTH, MOVIE_HEIGHT, 65)
	var frame_p: Dictionary = codec.call("decode_mei_p_frame", movie, 2, previous)
	var frame_b: Dictionary = codec.call("decode_mei_b_frame", movie, 1, previous, next)
	if not frame_i.get("ok", false) or frame_i["rgba"] != black:
		printerr("FAIL generated MEI I-frame: ", frame_i.get("error", "pixel mismatch"))
		return false
	if not frame_p.get("ok", false) or frame_p["rgba"] != previous:
		printerr("FAIL generated MEI P-frame: ", frame_p.get("error", "reference mismatch"))
		return false
	if not frame_b.get("ok", false) or frame_b["rgba"] != _rgba(MOVIE_WIDTH, MOVIE_HEIGHT, 44):
		printerr("FAIL generated MEI B-frame: ", frame_b.get("error", "rounded blend mismatch"))
		return false
	# Exercise a nonflat predictor with valid zero-residual MEI. The legacy
	# 4:2:1 filter rounds upward, unlike the game's separate shading effect.
	var impulse := _rgba(MOVIE_WIDTH, MOVIE_HEIGHT, 0)
	impulse.encode_u32((7 * MOVIE_WIDTH + 7) * 4, 0xffffffff)
	var filtered: Dictionary = codec.call("decode_mei_p_frame", movie, 2, impulse, 0x0800)
	var expected := _rgba(MOVIE_WIDTH, MOVIE_HEIGHT, 0)
	var spread := [16, 32, 16, 32, 64, 32, 16, 32, 16]
	for y in range(3):
		for x in range(3):
			expected.encode_u32(((y + 6) * MOVIE_WIDTH + x + 6) * 4,
				0xff000000 | spread[y * 3 + x] * 0x00010101)
	if not filtered.get("ok", false) or filtered["rgba"] != expected or filtered["reference_rgba"] != impulse:
		printerr("FAIL generated MEI filter: ", filtered.get("error", "rounded display or reference mismatch"))
		return false
	for flags: int in [0x0400, 0x0c00]:
		var unfiltered: Dictionary = codec.call("decode_mei_p_frame", movie, 2, impulse, flags)
		if not unfiltered.get("ok", false) or unfiltered["rgba"] != impulse or unfiltered["reference_rgba"] != impulse:
			printerr("FAIL generated MEI filter precedence: ", unfiltered.get("error", "display or reference mismatch"))
			return false
	return _exercise_mei_local_filter(codec, sound, chunk)


func _exercise_mei_local_filter(codec: Object, sound: PackedByteArray, chunk: PackedByteArray) -> bool:
	# Both macroblocks on the authored-local P-frame specify intra (no
	# motion) prediction. The first carries a Y DC value, the second is
	# black, giving the local filter a nonflat edge to operate on. The
	# following P-frame reuses their output with zero residual.
	var width := MOVIE_WIDTH * 2
	var movie := _container("Moving Entis Image",
		_section("FileHdr", _words([0x00020100, 0, 0, 3, 120])) +
		_section("ImageInf", _image_info(width, MOVIE_HEIGHT, true)) + sound,
		_section("ImageFrm", _movie_frame(0, 0, 2)) +
		_section("DiffeFrm", _movie_frame(0x09, 0, 2, true)) +
		_section("DiffeFrm", _movie_frame(1, 1, 2)) + chunk + chunk)
	var black := _rgba(width, MOVIE_HEIGHT, 0)
	var local: Dictionary = codec.call("decode_mei_p_frame", movie, 1, black)
	var raw: Dictionary = codec.call("decode_mei_p_frame", movie, 1, black, 0x0400)
	var forced: Dictionary = codec.call("decode_mei_p_frame", movie, 1, black, 0x0800)
	var disabled: Dictionary = codec.call("decode_mei_p_frame", movie, 1, black, 0x0c00)
	for frame: Dictionary in [local, raw, forced, disabled]:
		if not frame.get("ok", false):
			printerr("FAIL generated MEI local-filter movie: ", frame.get("error", "decode failure"))
			return false
	if raw["rgba"] == black or local["rgba"] == raw["rgba"] or local["reference_rgba"] != local["rgba"]:
		printerr("FAIL authored local MEI filter must propagate the changed pixels into the reference")
		return false
	if forced["rgba"] != local["rgba"] or forced["reference_rgba"] != raw["rgba"] \
		or disabled["rgba"] != raw["rgba"] or disabled["reference_rgba"] != raw["rgba"]:
		printerr("FAIL authored local MEI filter did not respect forced/disabled precedence")
		return false
	var following: Dictionary = codec.call("decode_mei_p_frame", movie, 2, local["reference_rgba"])
	if not following.get("ok", false) or following["rgba"] != local["rgba"]:
		printerr("FAIL next P-frame must reuse the authored-local prediction reference")
		return false
	return true


func _container(title: String, header: PackedByteArray, stream: PackedByteArray) -> PackedByteArray:
	var prefix := "Entis".to_ascii_buffer() + PackedByteArray([0x1a, 0, 0, 0, 1, 0, 3, 0, 0, 0, 0]) + title.to_ascii_buffer()
	prefix.resize(64)
	return prefix + _section("Header", header) + _section("Stream", stream)


func _section(tag: String, payload: PackedByteArray) -> PackedByteArray:
	var header := (tag + " ".repeat(8 - tag.length())).to_ascii_buffer()
	header.resize(16)
	header.encode_u64(8, payload.size())
	return header + payload


func _words(words: Array[int]) -> PackedByteArray:
	var bytes := PackedByteArray()
	bytes.resize(words.size() * 4)
	for index in words.size():
		bytes.encode_u32(index * 4, words[index])
	return bytes


func _image_info(width: int, height: int, movie: bool) -> PackedByteArray:
	# ERI: lossless RunLengthGamma, Gray8, 2x2 block. MEI: 4:1:1 DCT.
	if movie:
		return _words([0x00020200, 1, 0xffffffff, 1, width, -height, 32, 0, 0x00040101,
			0, 0, 0, 0, 3, 0, 0, 0])
	return _words([0x00020100, 0x03020000, 0xffffffff, 2, width, height, 8, 0, 0,
		0, 0, 0, 0, 1, 0, 0, 0])


func _movie_frame(flags: int, mode: int, macroblocks := 1, first_dc := false) -> PackedByteArray:
	# Each 16x16 macroblock has two zero operation words and, on
	# differential frames, one motion mode and four zero motion vectors.
	# The first Huffman repeat uses branch 0. Its increased weight moves it
	# past the escape leaf, so the remaining repeats use branch 1.
	var bits := "0" + "00000001" + "0" + "1".repeat(126) + "0" + _gamma(2 * macroblocks)
	if flags & 1:
		if mode == 0:
			bits += "0" + _gamma(macroblocks)
		else:
			bits += "1" + _gamma(macroblocks) + ("0" + _gamma(mode)).repeat(macroblocks)
		bits += "0" + _gamma(4 * macroblocks)
	if first_dc:
		# Initial Y0 DC=16, then the new zero token via the escape leaf.
		bits += "00010000" + "1" + "00000000" + _gamma(384 * macroblocks - 1)
	else:
		bits += "00000000" + _gamma(384 * macroblocks)
	return PackedByteArray([0x28, flags, 1, 8]) + _bit_bytes(bits)


func _gamma(value: int) -> String:
	if value == 1:
		return "0"
	var leading_bit := 1
	while (leading_bit << 1) <= value:
		leading_bit <<= 1
	var bits := "1"
	var mask := leading_bit >> 1
	while mask != 0:
		bits += ("1" if value & mask else "0") + ("0" if mask == 1 else "1")
		mask >>= 1
	return bits


func _bit_bytes(bits: String) -> PackedByteArray:
	var bytes := PackedByteArray()
	bytes.resize((bits.length() + 7) >> 3)
	for index in bits.length():
		if bits.unicode_at(index) == 49:
			bytes[index >> 3] |= 1 << (7 - (index & 7))
	return bytes


func _rgba(width: int, height: int, gray: int) -> PackedByteArray:
	var bytes := PackedByteArray()
	bytes.resize(width * height * 4)
	for index in range(0, bytes.size(), 4):
		bytes.encode_u32(index, 0xff000000 | gray * 0x00010101)
	return bytes
