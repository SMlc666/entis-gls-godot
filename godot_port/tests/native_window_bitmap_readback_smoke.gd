extends SceneTree
const Host = preload("res://scripts/csx_host.gd")
const Bitmap = preload("res://scripts/native_bitmap_compositor.gd")
var failed := false

func _initialize() -> void:
	_test_visible_dialogue()
	var host := Host.new()
	var window := Host.HostWindow.new(host)
	window.viewport_size = Vector2i(6, 4)
	var blue := _sprite(host, Vector2i(6, 4), Color.BLUE)
	window.add_sprite(20, blue)
	var red := _sprite(host, Vector2i(2, 2), Color.RED)
	red.position = Vector2i(-2, 1)
	red.magnification = Vector2(2, 1)
	window.add_sprite(10, red)
	var text := Host.HostSprite.new(0, host)
	text.text_content = "VISIBLE"
	text.is_visible = true
	window.add_sprite(1, text)
	var hidden := _sprite(host, Vector2i(6, 4), Color.YELLOW)
	hidden.transparency = 256
	window.add_sprite(-100, hidden)
	var stale := _sprite(host, Vector2i(6, 4), Color.LIME)
	window.root_sprites.append(stale) # stale, no longer actually owned
	var readback := window.readback_bitmap()
	_expect(readback.status == Bitmap.Status.OK and readback.image != null, "window surface captured")
	if readback.image != null:
		_expect(readback.image.get_size() == Vector2i(6, 4), "uses window viewport extents")
		_expect(readback.image.get_pixel(0, 1) == Color.RED and readback.image.get_pixel(1, 2) == Color.RED, "window root-position, magnification, depth and clip")
		_expect(readback.image.get_pixel(2, 1) == Color.BLUE and readback.image.get_pixel(0, 0) == Color.BLUE, "invisible and foreign roots never painted")
	_expect(readback.omitted_features == Bitmap.Omission.TEXT, "unsupported text is reported")
	var target := _sprite(host, Vector2i(6, 4), Color.WHITE)
	_expect(target.draw_image(window) == 1 and target.image.get_pixel(0, 1) == Color.RED,
		"DrawImage accepts a Window without a subtree flag")
	_expect(target.window_readback_omissions == Bitmap.Omission.TEXT,
		"DrawImage records incomplete software capture")
	window.viewport_size = Vector2i(10000, 10000)
	var checksum := target.image.get_data()
	_expect(target.draw_image(window) == 0 and target.image.get_data() == checksum,
		"over-budget window does not mutate the destination")
	window.detach_sprite(blue)
	window.detach_sprite(red)
	window.detach_sprite(text)
	window.detach_sprite(hidden)
	window.root_sprites.clear()
	host.shutdown_runtime()
	if not failed:
		print("PASS native Window DrawImage surface, transforms, omissions, limits")
	quit(1 if failed else 0)

func _sprite(host: Host, dimensions: Vector2i, color: Color) -> Host.HostSprite:
	var spr := Host.HostSprite.new(0, host)
	spr.create_sprite(0x04000001, dimensions.x, dimensions.y)
	spr.image.fill(color)
	spr.is_visible = true
	return spr

func _expect(ok: bool, msg: String) -> void:
	if not ok:
		failed = true
		printerr("FAIL ", msg)

func _test_visible_dialogue() -> void:
	var host := Host.new()
	var win := Host.HostWindow.new(host)
	win.viewport_size = Vector2i(150, 88)
	var bg := _sprite(host, win.viewport_size, Color.BLACK)
	win.add_sprite(20, bg)
	var label := Host.HostSprite.new(0, host)
	label.is_visible = true
	label.is_message_sprite = true
	label.size = Vector2i(144, 86)
	label.position = Vector2i(3, 1)
	label.message_origin = Vector2i(7, 32)
	label.text_content = "A　Z"
	label.message_visible_count = 1
	var white := {"font": {"size": "24"}, "text": {"color": "00FFFFFFH"}}
	var red := {"font": {"size": "24"}, "text": {"color": "00FF0000H"}}
	label.message_style = white
	label.message_retained_runs = [{"content": "Older", "origin": Vector2i(7, 0), "style": red, "border": false}]
	win.add_sprite(0, label)
	var state := win.readback_bitmap()
	_expect(state.image != null and (state.omitted_features & Bitmap.Omission.TEXT) == 0,
		"the regular CPU font atlas paints authored terms without a text omission")
	if state.image != null:
		var red_pixels := 0
		var lead_pixels := 0
		var hidden_pixels := 0
		for y in range(28):
			for x in range(10, 90):
				if state.image.get_pixel(x, y).r > 0.45 and state.image.get_pixel(x, y).g < 0.1:
					red_pixels += 1
		for y in range(35, 66):
			for x in range(10, 96):
				if state.image.get_pixel(x, y).g > 0.35:
					if x < 34: lead_pixels += 1
					else: hidden_pixels += 1
		_expect(red_pixels > 20 and lead_pixels > 10 and hidden_pixels == 0,
			"retained style/origin and current revealed prefix paint at their own locations")
		label.message_visible_count = -1
		var complete := win.readback_bitmap()
		var end_pixels := 0
		if complete.image != null:
			for y in range(35, 66):
				for x in range(34, 96):
					if complete.image.get_pixel(x, y).g > 0.35:
						end_pixels += 1
		_expect(end_pixels > 10,
			"a second distinct glyph rendered into a cached atlas is visible when revealed")
		_expect(label.readback_bitmap_subtree().omitted_features == Bitmap.Omission.TEXT,
			"sprite-local DrawImage subtree contract is unaltered")
	win.detach_sprite(label)
	win.detach_sprite(bg)
	host.shutdown_runtime()
