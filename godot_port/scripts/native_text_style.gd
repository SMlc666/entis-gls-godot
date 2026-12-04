extends RefCounted
## Godot theme projection for authored text. No VM, Host or window state.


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
	var face := str(font.get("face", ""))
	if not face.is_empty():
		var system_font := SystemFont.new()
		system_font.font_names = PackedStringArray([face])
		system_font.font_weight = 700 if font.get("bold") == "true" else 400
		system_font.font_italic = font.get("italic") == "true"
		label.add_theme_font_override(font_key, system_font)
	else:
		label.remove_theme_font_override(font_key)
	var font_size := maxi(1, int(font.get("size", 13)))
	label.add_theme_font_size_override(font_size_key, font_size)
	label.add_theme_color_override(color_key, _color(text))
	label.add_theme_color_override("font_shadow_color", _color(shadow) if not shadow.is_empty() else Color.TRANSPARENT)
	label.add_theme_constant_override("shadow_offset_x", int(shadow.get("x", 0)))
	label.add_theme_constant_override("shadow_offset_y", int(shadow.get("y", 0)))
	label.add_theme_constant_override("outline_size", 2 if font_bordering else 0)
	label.add_theme_color_override("font_outline_color", _color(shadow) if font_bordering and not shadow.is_empty() else Color.TRANSPARENT)
	label.vertical_alignment = VERTICAL_ALIGNMENT_TOP
	match arrange.get("align", "left"):
		"center": label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		"right": label.horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
		_: label.horizontal_alignment = HORIZONTAL_ALIGNMENT_LEFT
	if arrange.has("line_height"):
		var metrics := label.get_theme_font(font_key).get_height(font_size)
		label.add_theme_constant_override(spacing_key, int(arrange["line_height"]) - roundi(metrics))
	else:
		label.add_theme_constant_override(spacing_key, 0)


static func _color(attributes: Dictionary) -> Color:
	var value := str(attributes.get("color", "00FFFFFFH")).to_upper().trim_suffix("H")
	var color := Color.hex(((value.hex_to_int() & 0xffffff) << 8) | 0xff)
	color.a = 1.0 - clampf(float(attributes.get("transparency", 0)) / 256.0, 0.0, 1.0)
	return color
