extends RefCounted
## One mapping between the Entis 800x600 canvas and the current viewport.
## Visual projection and script-visible cursor queries use the same transform.
const Geometry = preload("res://scripts/native_render_geometry.gd")
const LOGICAL_SIZE := Vector2(800.0, 600.0)


static func fit(viewport_size: Vector2) -> Transform2D:
	if not viewport_size.is_finite():
		return Transform2D(Vector2.ZERO, Vector2.ZERO, Vector2.ZERO)
	var factor := maxf(0.0, minf(viewport_size.x / LOGICAL_SIZE.x, viewport_size.y / LOGICAL_SIZE.y))
	var origin := (viewport_size - LOGICAL_SIZE * factor) * 0.5
	return Transform2D(Vector2(factor, 0.0), Vector2(0.0, factor), origin)


static func logical_cursor(viewport_size: Vector2, viewport_point: Vector2) -> Vector2i:
	var inverse: Variant = Geometry.inverse_or_null(fit(viewport_size))
	if inverse == null or not viewport_point.is_finite():
		return Vector2i.ZERO
	return Geometry.rounded_point_or_zero(inverse * viewport_point)
