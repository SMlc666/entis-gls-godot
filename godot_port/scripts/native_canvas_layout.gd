extends RefCounted
## One mapping between the Entis 800x600 canvas and the current viewport.
## Visual projection and script-visible cursor queries use the same transform.
const LOGICAL_SIZE := Vector2(800.0, 600.0)


static func fit(viewport_size: Vector2) -> Transform2D:
	var factor := maxf(0.0, minf(viewport_size.x / LOGICAL_SIZE.x, viewport_size.y / LOGICAL_SIZE.y))
	var origin := (viewport_size - LOGICAL_SIZE * factor) * 0.5
	return Transform2D(Vector2(factor, 0.0), Vector2(0.0, factor), origin)


static func logical_cursor(viewport_size: Vector2, viewport_point: Vector2) -> Vector2i:
	var projection := fit(viewport_size)
	if projection.x.x <= 0.0:
		return Vector2i.ZERO
	var position := projection.affine_inverse() * viewport_point
	return Vector2i(roundi(position.x), roundi(position.y))
