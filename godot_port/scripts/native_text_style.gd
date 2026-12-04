extends RefCounted
## Godot theme projection and logical caret from the same authored text metrics.


const SMART_BREAKS := TextServer.BREAK_MANDATORY | TextServer.BREAK_WORD_BOUND | TextServer.BREAK_ADAPTIVE | TextServer.BREAK_TRIM_START_EDGE_SPACES | TextServer.BREAK_TRIM_END_EDGE_SPACES
static var _fonts: Dictionary = {}


static func apply(label: Control, style: Dictionary, font_bordering: bool = false) -> void:
	var font: Dictionary = style.get("font", {})
	var arrange: Dictionary = style.get("arrange", {})
	var text: Dictionary = style.get("text", {})
	var shadow: Dictionary = style.get("shadow", {})
	var rich := label is RichTextLabel
	var font_key := "normal_font" if rich else "font"
	var font_size_key := "normal_font_size" if rich else "font_size"
	var color_key := "default_color" if rich else "font_color"
	var spacing_key := "line_separation" if rich else "line_spacing"
	var system_font := _authored_font(font)
	if system_font != null:
		label.add_theme_font_override(font_key, system_font)
	else:
		label.remove_theme_font_override(font_key)
	var font_size := _font_size(font)
	label.add_theme_font_size_override(font_size_key, font_size)
	label.add_theme_color_override(color_key, _color(text))
	label.add_theme_color_override("font_shadow_color", _color(shadow) if not shadow.is_empty() else Color.TRANSPARENT)
	label.add_theme_constant_override("shadow_offset_x", int(shadow.get("x", 0)))
	label.add_theme_constant_override("shadow_offset_y", int(shadow.get("y", 0)))
	label.add_theme_constant_override("outline_size", 2 if font_bordering else 0)
	label.add_theme_color_override("font_outline_color", _color(shadow) if font_bordering and not shadow.is_empty() else Color.TRANSPARENT)
	label.vertical_alignment = VERTICAL_ALIGNMENT_TOP
	label.horizontal_alignment = _alignment(arrange)
	label.add_theme_constant_override(spacing_key, _line_spacing(arrange, label.get_theme_font(font_key), font_size))


## HostSprite takes the caret before a render frame or a typewriter tick.
## Use the same font, viewport-local width, spacing and smart wrapping as the
## native RichTextLabel. Return a local insertion point, not a desktop cursor.
static func message_end(content: String, width: int, style: Dictionary) -> Vector2i:
	if content.is_empty():
		return Vector2i.ZERO
	var attributes: Dictionary = style.get("font", {})
	var arrange: Dictionary = style.get("arrange", {})
	var font: Font = _authored_font(attributes)
	if font == null:
		font = ThemeDB.get_default_theme().get_font("normal_font", "RichTextLabel")
	var font_size := _font_size(attributes)
	var spacing := _line_spacing(arrange, font, font_size)
	var paragraph := TextParagraph.new()
	var x := 0.0
	var y := 0.0
	var lines := content.replace("\r\n", "\n").split("\n", true)
	for i in lines.size():
		paragraph.clear()
		paragraph.width = float(width) if width > 0 else -1.0
		paragraph.break_flags = SMART_BREAKS
		paragraph.tab_align(PackedFloat32Array([maxf(1.0, 4.0 * (font.get_char_size(32, font_size).x + font.get_spacing(TextServer.SPACING_SPACE)))]))
		if not lines[i].is_empty():
			paragraph.add_string(lines[i], font, font_size)
		var line_count := paragraph.get_line_count()
		if line_count == 0:
			x = 0.0
			if i + 1 < lines.size():
				y += font.get_height(font_size) + spacing
			continue
		for j in line_count:
			var line_size := paragraph.get_line_size(j)
			x = line_size.x
			if i + 1 < lines.size() or j + 1 < line_count:
				y += line_size.y + spacing
	if width > 0:
		match _alignment(arrange):
			HORIZONTAL_ALIGNMENT_CENTER: x += floorf((float(width) - x) * 0.5)
			HORIZONTAL_ALIGNMENT_RIGHT: x = float(width)
	return Vector2i(roundi(x), roundi(y))


static func _authored_font(attributes: Dictionary) -> SystemFont:
	var face := str(attributes.get("face", ""))
	if face.is_empty():
		return null
	var weight := 700 if attributes.get("bold") == "true" else 400
	var italic: bool = attributes.get("italic") == "true"
	var key := [face, weight, italic]
	if _fonts.has(key):
		return _fonts[key] as SystemFont
	var font := SystemFont.new()
	font.font_names = PackedStringArray([face])
	font.font_weight = weight
	font.font_italic = italic
	if _fonts.size() >= 16:
		_fonts.erase(_fonts.keys()[0])
	_fonts[key] = font
	return font


static func _font_size(attributes: Dictionary) -> int:
	return maxi(1, int(attributes.get("size", 13)))


static func _line_spacing(arrange: Dictionary, font: Font, size: int) -> int:
	return int(arrange["line_height"]) - roundi(font.get_height(size)) if arrange.has("line_height") else 0


static func _alignment(arrange: Dictionary) -> HorizontalAlignment:
	match arrange.get("align", "left"):
		"center": return HORIZONTAL_ALIGNMENT_CENTER
		"right": return HORIZONTAL_ALIGNMENT_RIGHT
		_: return HORIZONTAL_ALIGNMENT_LEFT


static func _color(attributes: Dictionary) -> Color:
	var value := str(attributes.get("color", "00FFFFFFH")).to_upper().trim_suffix("H")
	var color := Color.hex(((value.hex_to_int() & 0xffffff) << 8) | 0xff)
	color.a = 1.0 - clampf(float(attributes.get("transparency", 0)) / 256.0, 0.0, 1.0)
	return color
