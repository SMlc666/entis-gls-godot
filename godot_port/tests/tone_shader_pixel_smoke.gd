extends SceneTree

const AdvPlayerScript = preload("res://scripts/adv_player.gd")
const RGB_TOLERANCE := 0.01
const ALPHA_TOLERANCE := 0.006

var viewport: SubViewport
var parent_item: Node2D
var polygon: Polygon2D
var material: ShaderMaterial
var source_texture: ImageTexture
var mask_texture: ImageTexture
var tile_texture: ImageTexture

func _initialize() -> void:
	_run.call_deferred()


func _run() -> void:
	print("tone pixel renderer method: ", RenderingServer.get_current_rendering_method())
	var script_instance = AdvPlayerScript.new()
	var shader_source: String = script_instance.get_script().get_script_constant_map()["TONE_SHADER_CODE"]
	script_instance.free()
	var shader := Shader.new()
	# Disable framebuffer blending so readback exposes fragment output RGBA directly.
	shader.code = shader_source.replace("shader_type canvas_item;", "shader_type canvas_item;\nrender_mode blend_disabled;")
	material = ShaderMaterial.new()
	material.shader = shader
	material.set_shader_parameter("filter_mode", 3)
	material.set_shader_parameter("intensity", 1.0)

	var source_image := Image.create(1, 1, false, Image.FORMAT_RGBA8)
	source_image.set_pixel(0, 0, Color(204.0 / 255.0, 102.0 / 255.0, 51.0 / 255.0, 128.0 / 255.0))
	source_texture = ImageTexture.create_from_image(source_image)
	var mask_image := Image.create(1, 1, false, Image.FORMAT_RGBA8)
	mask_image.set_pixel(0, 0, Color(128.0 / 255.0, 0.0, 0.0, 1.0))
	mask_texture = ImageTexture.create_from_image(mask_image)
	material.set_shader_parameter("alpha_mask_texture", mask_texture)

	viewport = SubViewport.new()
	viewport.size = Vector2i(1, 1)
	viewport.transparent_bg = true
	viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	root.add_child(viewport)
	parent_item = Node2D.new()
	viewport.add_child(parent_item)
	polygon = Polygon2D.new()
	# Canvas origin is the viewport's top-left. At the only pixel center (0.5, 0.5),
	# this geometry gives barycentric UV exactly (0.5, 0.5), strictly inside the quad.
	polygon.polygon = PackedVector2Array([Vector2(-0.5, -0.5), Vector2(1.5, -0.5), Vector2(1.5, 1.5), Vector2(-0.5, 1.5)])
	polygon.uv = PackedVector2Array([Vector2.ZERO, Vector2.RIGHT, Vector2.ONE, Vector2.DOWN])
	polygon.vertex_colors = PackedColorArray([Color(0.5, 1.0, 0.25, 0.8), Color(0.5, 1.0, 0.25, 0.8), Color(0.5, 1.0, 0.25, 0.8), Color(0.5, 1.0, 0.25, 0.8)])
	polygon.texture = source_texture
	polygon.material = material
	parent_item.add_child(polygon)

	parent_item.modulate = Color(0.5, 0.75, 1.0, 0.5)
	polygon.modulate = Color(1.0, 0.5, 0.8, 0.5)
	polygon.self_modulate = Color(0.5, 1.0, 0.5, 0.5)

	await process_frame
	await process_frame
	var first: Variant = _read_pixel()
	if first == null:
		_fail("pixel readback unavailable; a supported rendered backend is required")
		return
	# Negative tone=(51,153,204,128)/255 then V*P*M*S.
	if not _assert_color(first, Color(0.025, 0.225, 0.08, 0.05), "tone + vertex/parent/child/self modulation"):
		return

	material.set_shader_parameter("alpha_mask_ready", true)
	material.set_shader_parameter("alpha_mask_range", 1.0)
	material.set_shader_parameter("alpha_mask_blend", 128.0)
	await process_frame
	await process_frame
	var masked: Variant = _read_pixel()
	if masked == null:
		_fail("pixel readback unavailable during alpha-mask case")
		return
	if not _assert_color(masked, Color(0.025, 0.225, 0.08, 0.05 * 128.0 / 255.0), "tone + alpha mask"):
		return

	# Give every vertex the same UV (0,.5), so the single viewport sample cannot
	# interpolate toward a texel boundary. With repeat (2,1), scroll .25/.75
	# produces source UV (.25,.5)/(.75,.5), exactly at each texel center.
	var tile_image := Image.create(2, 1, false, Image.FORMAT_RGBA8)
	tile_image.set_pixel(0, 0, Color(204.0 / 255.0, 102.0 / 255.0, 51.0 / 255.0, 128.0 / 255.0))
	tile_image.set_pixel(1, 0, Color(64.0 / 255.0, 128.0 / 255.0, 192.0 / 255.0, 1.0))
	tile_texture = ImageTexture.create_from_image(tile_image)
	polygon.texture = tile_texture
	polygon.uv = PackedVector2Array([Vector2(0.0, 0.5), Vector2(0.0, 0.5), Vector2(0.0, 0.5), Vector2(0.0, 0.5)])
	polygon.texture_filter = CanvasItem.TEXTURE_FILTER_NEAREST
	material.set_shader_parameter("alpha_mask_ready", false)
	material.set_shader_parameter("sprite_tile_image", true)
	material.set_shader_parameter("sprite_repeat_scale", Vector2(2.0, 1.0))
	material.set_shader_parameter("sprite_scroll_uv", Vector2(0.25, 0.0))
	await process_frame
	await process_frame
	var tile_first: Variant = _read_pixel()
	if tile_first == null:
		_fail("pixel readback unavailable during TileImage first-texel case")
		return
	if not _assert_color(tile_first, Color(0.025, 0.225, 0.08, 0.05), "TileImage first texel"):
		return
	material.set_shader_parameter("sprite_scroll_uv", Vector2(0.75, 0.0))
	await process_frame
	await process_frame
	var tile_second: Variant = _read_pixel()
	if tile_second == null:
		_fail("pixel readback unavailable during TileImage scroll case")
		return
	var second_expected := Color(0.125 * 191.0 / 255.0, 0.375 * 127.0 / 255.0, 0.1 * 63.0 / 255.0, 0.1)
	if not _assert_color(tile_second, second_expected, "TileImage scrolled second texel"):
		return
	material.set_shader_parameter("sprite_tile_image", false)
	polygon.texture = source_texture
	polygon.texture_filter = CanvasItem.TEXTURE_FILTER_PARENT_NODE

	parent_item.modulate.a = 0.25
	await process_frame
	await process_frame
	var faded: Variant = _read_pixel()
	if faded == null:
		_fail("pixel readback unavailable during fade case")
		return
	if not _assert_color(faded, Color(0.025, 0.225, 0.08, 0.025), "tone + parent alpha fade"):
		return

	_cleanup()
	print("PASS tone shader pixel output")
	quit(0)


func _read_pixel() -> Variant:
	if not is_instance_valid(viewport):
		return null
	var image: Image = viewport.get_texture().get_image()
	if image == null or image.is_empty():
		return null
	return image.get_pixel(0, 0)


func _assert_color(actual: Color, expected: Color, label: String) -> bool:
	print("sample ", label, ": actual=", actual, " expected=", expected, " rgb_tol=", RGB_TOLERANCE, " alpha_tol=", ALPHA_TOLERANCE)
	var actual_channels := [actual.r, actual.g, actual.b, actual.a]
	var expected_channels := [expected.r, expected.g, expected.b, expected.a]
	for index in range(4):
		var tolerance := ALPHA_TOLERANCE if index == 3 else RGB_TOLERANCE
		if absf(actual_channels[index] - expected_channels[index]) > tolerance:
			_fail("%s channel %d expected %.6f ± %.4f, got %.6f" % [label, index, expected_channels[index], tolerance, actual_channels[index]])
			return false
	return true


func _cleanup() -> void:
	if is_instance_valid(viewport):
		root.remove_child(viewport)
		viewport.queue_free()
	polygon = null
	parent_item = null
	material = null
	source_texture = null
	mask_texture = null
	tile_texture = null
	viewport = null


func _fail(message: String) -> void:
	printerr("FAIL tone shader pixel smoke: ", message)
	_cleanup()
	quit(1)
