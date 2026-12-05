extends RefCounted
## Bounded, synchronous rendition of authored label text for Window bitmap
## reads. The viewport still owns ordinary presentation. This is not a GPU
## screenshot, nor a promise of identical platform font rasterization.

const Style = preload("res://scripts/native_text_style.gd")
const MAX_EXTENT := 2048

class Budget extends RefCounted:
	var surface_pixels := 2_097_152
	var raster_pixels := 2_097_152
	var characters := 8192
	var glyph_ops := 16384
	var atlases: Dictionary = {}
	var glyphs_in_atlas: Dictionary = {}


static func make_surface(extent: Vector2i, budget: Budget) -> Image:
	if extent.x <= 0 or extent.y <= 0 or extent.x > MAX_EXTENT or extent.y > MAX_EXTENT:
		return null
	var area := extent.x * extent.y
	if area > budget.surface_pixels:
		return null
	budget.surface_pixels -= area
	return Image.create(extent.x, extent.y, false, Image.FORMAT_RGBA8)


static func paint(target: Image, content: String, origin: Vector2i, authored: Dictionary,
		border: bool, visible_count: int, reveal: Vector3, budget: Budget) -> bool:
	if content.is_empty() or visible_count == 0:
		return true
	if content.length() > budget.characters or target == null:
		return false
	if origin.x < -MAX_EXTENT or origin.y < -MAX_EXTENT:
		return false
	if origin.x >= target.get_width() or origin.y >= target.get_height():
		return true
	budget.characters -= content.length()
	var attributes: Dictionary = authored.get("font", {})
	var arrange: Dictionary = authored.get("arrange", {})
	var text_info: Dictionary = authored.get("text", {})
	var shadow: Dictionary = authored.get("shadow", {})
	var font: Font = Style._authored_font(attributes)
	if font == null:
		font = ThemeDB.get_default_theme().get_font("normal_font", "RichTextLabel")
	var size := Style._font_size(attributes)
	if font == null or size > 256:
		return false
	var width := maxi(1, target.get_width() - origin.x)
	var paragraph := TextParagraph.new()
	var server := TextServerManager.get_primary_interface()
	var spacing := Style._line_spacing(arrange, font, size)
	if spacing < -MAX_EXTENT or spacing > MAX_EXTENT:
		return false
	var foreground := Style._color(text_info)
	var shadow_color := Style._color(shadow) if not shadow.is_empty() else Color.TRANSPARENT
	var shadow_x := int(shadow.get("x", 0))
	var shadow_y := int(shadow.get("y", 0))
	if shadow_x < -MAX_EXTENT or shadow_x > MAX_EXTENT or shadow_y < -MAX_EXTENT or shadow_y > MAX_EXTENT:
		return false
	var shadow_offset := Vector2i(shadow_x, shadow_y)
	var y := float(origin.y)
	var index := 0
	var complete := true
	for line: String in content.replace("\r\n", "\n").split("\n", true):
		paragraph.clear()
		paragraph.width = float(width)
		paragraph.break_flags = Style.SMART_BREAKS
		paragraph.tab_align(PackedFloat32Array([maxf(1.0, 4.0 * (font.get_char_size(32, size).x + font.get_spacing(TextServer.SPACING_SPACE)))]))
		if not line.is_empty():
			paragraph.add_string(line, font, size)
		var line_count := paragraph.get_line_count()
		if line_count == 0:
			y += font.get_height(size) + spacing
		for li in range(line_count):
			if y >= float(target.get_height()):
				return complete
			var measure := paragraph.get_line_size(li)
			var x := float(origin.x)
			match Style._alignment(arrange):
				HORIZONTAL_ALIGNMENT_CENTER: x += floorf((float(width) - measure.x) * 0.5)
				HORIZONTAL_ALIGNMENT_RIGHT: x += float(width) - measure.x
			var baseline := y + paragraph.get_line_ascent(li)
			var glyphs := server.shaped_text_get_glyphs(paragraph.get_line_rid(li))
			for glyph: Dictionary in glyphs:
				var start := index + int(glyph["start"])
				var end := index + int(glyph["end"])
				var fade := clampf((reveal.x - float(start) * reveal.y) / reveal.z, 0.0, 1.0) if reveal.z > 0.0 else 1.0
				var repetitions := maxi(1, int(glyph["repeat"]))
				if repetitions > budget.glyph_ops:
					return false
				budget.glyph_ops -= repetitions
				for repeat in range(repetitions):
					if fade > 0.0 and (visible_count < 0 or end <= visible_count):
						var glyph_pos := Vector2(x, baseline) + Vector2(glyph["offset"])
						var glyph_color := foreground
						var outline_color := shadow_color
						glyph_color.a *= fade
						outline_color.a *= fade
						if outline_color.a > 0.0:
							complete = _glyph(server, target, glyph, glyph_pos + Vector2(shadow_offset), outline_color, 0, budget) and complete
							if border:
								complete = _glyph(server, target, glyph, glyph_pos, outline_color, 2, budget) and complete
						complete = _glyph(server, target, glyph, glyph_pos, glyph_color, 0, budget) and complete
					x += float(glyph["advance"])
			y += measure.y + spacing
		index += line.length() + 1
	return complete


static func _glyph(server: TextServer, target: Image, glyph: Dictionary, pos: Vector2,
		color: Color, outline: int, budget: Budget) -> bool:
	var rid: RID = glyph["font_rid"]
	var flags := int(glyph["flags"])
	if (flags & (TextServer.GRAPHEME_IS_SPACE | TextServer.GRAPHEME_IS_VIRTUAL)) != 0:
		return true
	if not rid.is_valid():
		return false
	var glyph_index := int(glyph["index"])
	var glyph_size := Vector2i(int(glyph["font_size"]), outline)
	server.font_render_glyph(rid, glyph_size, glyph_index)
	var atlas_index := server.font_get_glyph_texture_idx(rid, glyph_size, glyph_index)
	if atlas_index < 0:
		return false
	var key := [rid, glyph_size, atlas_index]
	var glyph_key := [rid, glyph_size, glyph_index]
	var uv := Rect2i(server.font_get_glyph_uv_rect(rid, glyph_size, glyph_index))
	var atlas: Image = budget.atlases.get(key)
	# Refresh for every novel glyph even when it fits inside an already
	# cached atlas. Some TextServer implementations may return a snapshot.
	if not budget.glyphs_in_atlas.has(glyph_key) or not _atlas_contains(atlas, uv):
		if not budget.atlases.has(key) and budget.atlases.size() >= 64:
			return false
		atlas = server.font_get_texture_image(rid, glyph_size, atlas_index)
		if not _atlas_contains(atlas, uv):
			return false
		budget.atlases[key] = atlas
		budget.glyphs_in_atlas[glyph_key] = true
	var at := Vector2i((pos + server.font_get_glyph_offset(rid, glyph_size, glyph_index)).round())
	var clipped := Rect2i(at, uv.size).intersection(Rect2i(Vector2i.ZERO, target.get_size()))
	budget.raster_pixels -= clipped.get_area()
	if budget.raster_pixels < 0:
		return false
	for y in range(clipped.position.y, clipped.end.y):
		for x in range(clipped.position.x, clipped.end.x):
			var alpha := atlas.get_pixel(x - at.x + uv.position.x, y - at.y + uv.position.y).a * color.a
			if alpha > 0.0:
				var over := color
				over.a = alpha
				target.set_pixel(x, y, target.get_pixel(x, y).blend(over))
	return true

static func _atlas_contains(atlas: Image, rect: Rect2i) -> bool:
	# A regular grayscale atlas stores coverage in alpha. Color and distance
	# field atlases are a different rendering contract, not flat alpha masks.
	return (atlas != null and atlas.get_format() == Image.FORMAT_LA8
		and atlas.get_width() <= MAX_EXTENT and atlas.get_height() <= MAX_EXTENT
		and Rect2i(Vector2i.ZERO, atlas.get_size()).encloses(rect))
