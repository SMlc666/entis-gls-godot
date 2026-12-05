extends RefCounted
## Native alpha-image scope applies to the composited sprite group, not each
## leaf separately. Group the existing CanvasItem RID without changing UI
## topology, renderer ownership, hit testing or sprite transforms.
const MATERIAL_KEY := &"entis_group_mask_material"
const CODE := """
shader_type canvas_item;
render_mode unshaded;
uniform sampler2D group_buffer : hint_screen_texture, repeat_disable, filter_nearest;
uniform sampler2D alpha_image : repeat_disable, filter_nearest;
uniform vec2 extent = vec2(1.0);
uniform float mask_range = 8.0;
uniform float mask_blend = 0.0;
varying vec2 group_pixel;
void vertex() {
	group_pixel = VERTEX;
}
void fragment() {
	vec4 group_color = textureLod(group_buffer, SCREEN_UV, 0.0);
	if (group_color.a > 0.0001) {
		group_color.rgb /= group_color.a;
	}
	vec2 mask_uv = group_pixel / extent;
	if (any(lessThan(mask_uv, vec2(0.0))) || any(greaterThanEqual(mask_uv, vec2(1.0)))) {
		COLOR = vec4(0.0);
	} else {
		float mask_value = texture(alpha_image, mask_uv).r * 255.0;
		float alpha_base = 256.0 - (mask_range * 256.0 + 256.0) * clamp(mask_blend, 0.0, 256.0) / 256.0;
		float mask_factor = clamp(floor(mask_value * mask_range + 0.5) + alpha_base, 0.0, 255.0) / 255.0;
		COLOR *= vec4(group_color.rgb, group_color.a * mask_factor);
	}
}
"""
static var _shader: Shader


static func apply(node: CanvasItem, mask: Texture2D, extent: Vector2, mask_range: int, blend: int) -> void:
	var current := node.get_meta(MATERIAL_KEY, null) as ShaderMaterial if node.has_meta(MATERIAL_KEY) else null
	if mask == null or mask_range <= 0 or mask_range >= 256 or extent.x <= 0.0 or extent.y <= 0.0:
		if current != null:
			RenderingServer.canvas_item_set_canvas_group_mode(node.get_canvas_item(), RenderingServer.CANVAS_GROUP_MODE_DISABLED)
			node.material = null
			current.set_shader_parameter("alpha_image", null)
			node.remove_meta(MATERIAL_KEY)
		return
	if current == null:
		if _shader == null:
			_shader = Shader.new()
			_shader.code = CODE
		current = ShaderMaterial.new()
		current.shader = _shader
		node.material = current
		node.set_meta(MATERIAL_KEY, current)
		RenderingServer.canvas_item_set_canvas_group_mode(node.get_canvas_item(),
			RenderingServer.CANVAS_GROUP_MODE_TRANSPARENT, 1.0, true, 0.0, false)
	current.set_shader_parameter("alpha_image", mask)
	current.set_shader_parameter("extent", extent)
	current.set_shader_parameter("mask_range", float(mask_range))
	current.set_shader_parameter("mask_blend", float(blend))
