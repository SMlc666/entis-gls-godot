extends SceneTree

const Adv = preload("res://scripts/adv_player.gd")
const CsxHostClass = preload("res://scripts/csx_host.gd")
const CsxVMClass = preload("res://scripts/csx_vm.gd")


func _initialize() -> void:
	var host := CsxHostClass.new()
	var sprite := CsxHostClass.HostSprite.new(0, host)
	var effect := CsxVMClass.CsxInstance.new("EffectParam")
	effect.set_field("strType", "WaveCircle")
	effect.set_field("nShakingWidth", 7)
	effect.set_field("nMeshSize", 12)
	effect.set_field("nFrequency", 24)
	effect.set_field("nInterval", 100)
	effect.set_field("nDegreeStep", 32)
	effect.set_field("nFlags", 4)
	if sprite.set_effect_parameter(effect) != 0:
		_fail("WaveCircle effect parameters must be accepted")
		return
	if sprite.fields.get("effect_mesh_size") != 12 or sprite.fields.get("effect_shaking_width") != 7 or sprite.fields.get("effect_frequency") != 24:
		_fail("WaveCircle must preserve the original mesh and radial wave parameters")
		return
	if not host.active_effect_sprites.has(sprite.get_instance_id()):
		_fail("Animated WaveCircle must register for host advancement")
		return
	host.advance_sprite_animations(0.1)
	if sprite.blending != 32:
		_fail("WaveCircle degree must advance by nDegreeStep each nInterval")
		return
	host.sprite_animation_flags &= ~4
	host.advance_sprite_animations(0.1)
	if sprite.blending != 0:
		_fail("WaveCircle degree must return to zero when animeEffect is disabled")
		return
	var tile_effect := CsxVMClass.CsxInstance.new("EffectParam")
	var view_size := CsxVMClass.CsxInstance.new("ISize")
	view_size.set_field("w", 800)
	view_size.set_field("h", 600)
	var tile_speed := CsxVMClass.CsxInstance.new("IPoint")
	tile_speed.set_field("x", 1)
	tile_speed.set_field("y", 0)
	tile_effect.set_field("strType", "TileImage")
	tile_effect.set_field("sizeView", view_size)
	tile_effect.set_field("ptSpeed", tile_speed)
	tile_effect.set_field("nInterval", 100)
	tile_effect.set_field("nDegreeStep", 0)
	# The CSX sprite remains at source-image dimensions; TileImage's sizeView
	# defines the tiled viewport and therefore the scroll wrap boundary.
	sprite.size = Vector2i(96, 36)
	if sprite.set_effect_parameter(tile_effect) != 0:
		_fail("Original TileImage parameters must be accepted")
		return
	if sprite.get_render_size() != Vector2i(800, 600) or sprite.fields.get("effect_scroll_speed") != Vector2i(1, 0):
		_fail("TileImage must preserve the original view size and pixel speed")
		return
	host.sprite_animation_flags |= 4
	host.advance_sprite_animations(0.099)
	if sprite.fields.get("effect_scroll") != Vector2i.ZERO:
		_fail("TileImage must wait for nInterval before scrolling")
		return
	host.advance_sprite_animations(0.001)
	if sprite.fields.get("effect_scroll") != Vector2i(-799, 0):
		_fail("TileImage must advance one pixel and wrap at the 800-pixel view boundary")
		return
	var vm := CsxVMClass.new(host)
	var mesh_values: Array = [
		0.0, 0.0, 64.0, 0.0, 0.0, 64.0, 64.0, 64.0,
		0.0, 0.0, 64.0, 10.0, 10.0, 64.0, 64.0, 64.0,
	]
	var mesh_result: Variant = vm._dispatch_sprite_method(sprite, "SetMeshWarpEffect", [mesh_values, 2, 1, 1])
	if mesh_result != 0 or sprite.fields.get("effect_type") != "MeshWarp":
		_fail("SetMeshWarpEffect must accept native flattened mesh arrays")
		return
	if sprite.fields["effect_mesh_frames"].size() != 2 or sprite.fields["effect_mesh_base"].size() != 4:
		_fail("SetMeshWarpEffect must retain all morph frames and its generated base mesh")
		return
	if vm._dispatch_sprite_method(sprite, "SetMeshWarpEffect", [[], 0, 0, 0]) != 1:
		_fail("SetMeshWarpEffect must report invalid dimensions as Entis Error 1")
		return
	if not _mesh_warp_interpolation(vm, sprite):
		return
	print("PASS WaveCircle, TileImage and MeshWarp port interpolation contract")
	quit(0)


# The authored original executable/CSX do not expose a MeshWarp witness.
# Record the current renderer at both endpoints, multiple interior values
# and the 3-interval integer boundaries without claiming original equivalence.
func _mesh_warp_interpolation(vm: CsxVMClass, sprite: CsxHostClass.HostSprite) -> bool:
	var player := Adv.new()
	var image := Image.create(8, 8, false, Image.FORMAT_RGBA8)
	sprite.texture = ImageTexture.create_from_image(image)
	sprite.size = Vector2i(8, 8)
	var frames: Array = []
	for offset in [0, 16, 32, 48]:
		frames.append_array([offset, 0, offset + 8, 0, offset, 8, offset + 8, 8])
	var samples := {
		0: 0.0, 42: 16.0 * 42.0 / 85.0,
		85: 16.0, 86: 16.0 + 16.0 / 85.0,
		170: 32.0, 171: 32.0 + 16.0 / 85.0,
		255: 48.0, 256: 48.0,
	}
	var passed: bool = vm._dispatch_sprite_method(sprite, "SetMeshWarpEffect", [frames, 4, 1, 1]) == 0
	if passed:
		for degree: int in samples:
			sprite.blending = degree
			var mesh: ArrayMesh = player._build_native_mesh_warp(sprite)
			if mesh == null or mesh.get_surface_count() != 1:
				passed = false
				break
			var mesh_data: Array = mesh.surface_get_arrays(0)
			var vertices: PackedVector3Array = mesh_data[Mesh.ARRAY_VERTEX]
			var uv: PackedVector2Array = mesh_data[Mesh.ARRAY_TEX_UV]
			if vertices.size() != 4 or uv.size() != 4 or not is_equal_approx(vertices[0].x, float(samples[degree])) or not uv[3].is_equal_approx(Vector2.ONE):
				printerr("MeshWarp interpolation differs at degree ", degree, ": ", vertices, " / ", uv)
				passed = false
				break
	player.free()
	if not passed:
		_fail("MeshWarp must preserve the witnessed port endpoints and integer interval behavior")
	return passed


func _fail(message: String) -> void:
	printerr("FAIL ", message)
	quit(1)
