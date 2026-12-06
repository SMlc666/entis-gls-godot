extends RefCounted
## Integer, source-indexed horizontal layout. The same result feeds the
## native caret, screen glyphs and the synchronous Window bitmap.
## Advances come from the selected local face, not a Windows metric oracle.

const NO_LINE_START := ",.!?;:)]，．、。！？；：」】）〕｝〉》』ぁぃぅぇぉっゃゅょァィゥェォッャュョー～"
const MAX_CHARACTERS := 8192
const MAX_WIDTH := 16384
const MAX_LINE_STEP := 2048
const MAX_KINSOKU := 3
const MIN_HYPHEN_WORD := 6

static func resolve_size(font: Font, request: int, default_px: int = 16) -> int:
	# LOGFONT: negative = character (em) height, positive = cell height.
	# TextServer sizes specify the em. For positive cells choose the largest
	# integer em that fits, using the resolved local face's cell height.
	if request == 0:
		return clampi(default_px, 1, 256)
	var magnitude := clampi(absi(clampi(request, -256, 256)), 1, 256)
	if request < 0:
		return magnitude
	var lo := 1
	var hi := magnitude
	while lo < hi:
		var mid := (lo + hi + 1) / 2
		if roundi(font.get_height(mid)) <= magnitude:
			lo = mid
		else:
			hi = mid - 1
	return lo

static func build(content: String, font: Font, size: int, width: int, arrange: Dictionary, message: bool = false) -> Dictionary:
	if font == null or content.length() > MAX_CHARACTERS or size < 1 or size > 256:
		return {"ok": false}
	var server := TextServerManager.get_primary_interface()
	var chars := content
	var cache := {}
	var shape := TextLine.new()
	var advances := PackedInt32Array()
	advances.resize(chars.length())
	for i in chars.length():
		var c := chars.unicode_at(i)
		if c >= 32:
			advances[i] = _glyph(c, font, size, server, shape, cache).width
	var dash := _glyph(45, font, size, server, shape, cache)
	var indent := clampi(int(arrange.get("indent", 0)), 0, MAX_WIDTH)
	var step := clampi(int(arrange.get("line_height", roundi(font.get_height(size)))), 1, MAX_LINE_STEP)
	# The original message glyph origin is line height - glyph bearing - 1.
	# Static controls retain a font ascent baseline outside that path.
	var ascent := step - 1 if message and arrange.has("line_height") else roundi(font.get_ascent(size))
	var line_width := clampi(width, 0, MAX_WIDTH) if width > 0 else MAX_WIDTH
	var placements: Array[Dictionary] = []
	var line_ends := PackedInt32Array()
	var begin := 0
	var y := 0
	var caret := Vector2i.ZERO
	while begin < chars.length():
		var stop := begin
		var used := 0
		var hard_break := false
		var initial := 0 if begin == 0 else mini(indent, line_width - 1)
		while stop < chars.length():
			if chars.unicode_at(stop) == 10:
				hard_break = true
				break
			if used + advances[stop] + initial > line_width:
				break
			used += advances[stop]
			stop += 1
		var hyphen := false
		if not hard_break and stop < chars.length() and stop > begin:
			var fit := stop
			while stop > begin and NO_LINE_START.contains(chars[stop]) and fit - stop <= MAX_KINSOKU:
				stop -= 1
			if stop <= begin or fit - stop > MAX_KINSOKU:
				stop = fit
			used = _width(advances, begin, stop)
			if _is_alphabet(chars.unicode_at(stop)):
				var left := stop
				var right := stop
				while left > begin and _is_alphabet(chars.unicode_at(left - 1)):
					left -= 1
				while right < chars.length() and right - left < MIN_HYPHEN_WORD and _is_alphabet(chars.unicode_at(right)):
					right += 1
				if stop - left > 2 and right - left >= MIN_HYPHEN_WORD:
					while stop > left and initial + used + dash.width > line_width:
						stop -= 1
						used -= advances[stop]
					hyphen = stop > left
				elif left > begin:
					stop = left
				if stop <= begin:
					stop = fit
					hyphen = false
		if not hard_break and stop <= begin:
			stop = begin + 1 # Guaranteed progress for overwide glyphs.
		used = _width(advances, begin, stop) + (int(dash.width) if hyphen else 0)
		var x := initial
		match str(arrange.get("align", "left")):
			"center": x += maxi(0, (line_width - initial - used) / 2) if width > 0 else 0
			"right": x += maxi(0, line_width - initial - used) if width > 0 else 0
		for i in range(begin, stop):
			var c := chars.unicode_at(i)
			if c >= 32 and c != 32 and c != 0x3000:
				var info := _glyph(c, font, size, server, shape, cache)
				placements.append({"glyph": info.glyph, "at": Vector2i(x, y + ascent), "index": i})
			x += advances[i]
		if hyphen:
			placements.append({"glyph": dash.glyph, "at": Vector2i(x, y + ascent), "index": stop - 1})
			x += dash.width
		line_ends.append(stop)
		caret = Vector2i(x, y)
		begin = stop + (1 if hard_break else 0)
		if begin < chars.length() or hard_break:
			y += step
			caret = Vector2i(mini(indent, line_width - 1), y)
	return {"ok": true, "placements": placements, "caret": caret, "line_ends": line_ends, "line_step": step, "baseline": ascent, "em_size": size, "font": font}

static func _is_alphabet(c: int) -> bool:
	return (c >= 65 and c <= 90) or (c >= 97 and c <= 122)

static func _width(widths: PackedInt32Array, begin: int, end: int) -> int:
	var value := 0
	for i in range(begin, end):
		value += widths[i]
	return value

static func _glyph(c: int, font: Font, size: int, server: TextServer, shape: TextLine, cache: Dictionary) -> Dictionary:
	if cache.has(c):
		return cache[c]
	# One character at a time: no Godot kerning, ligatures, or cluster-based
	# advances. TextServer still performs the platform's glyph fallback.
	shape.clear()
	shape.add_string(String.chr(c), font, size, "ja")
	var glyphs := server.shaped_text_get_glyphs(shape.get_rid())
	var glyph: Dictionary = glyphs[0] if not glyphs.is_empty() else {}
	var result := {"glyph": glyph, "width": maxi(0, roundi(shape.get_line_width()))}
	cache[c] = result
	return result
