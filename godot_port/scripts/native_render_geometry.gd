extends RefCounted
## Shared validation at the boundary to rendering and input geometry.
## Callers retain their own original-space transforms and singular thresholds.

const INT32_LIMIT := 2147483648.0


static func can_project_sprite(scale: Vector2, rotation_degrees: float) -> bool:
	return scale.is_finite() and is_finite(rotation_degrees) and scale.x != 0.0 and scale.y != 0.0


static func inverse_or_null(transform: Transform2D, min_abs_det: float = 0.0) -> Variant:
	if not transform.is_finite():
		return null
	var det := transform.determinant()
	if not is_finite(det) or absf(det) <= min_abs_det:
		return null
	var inverse := transform.affine_inverse()
	return inverse if inverse.is_finite() else null


static func has_finite_area(rect: Rect2) -> bool:
	return rect.position.is_finite() and rect.size.is_finite() and rect.end.is_finite() and rect.has_area()


static func fits_int32(value: float) -> bool:
	return is_finite(value) and value >= -INT32_LIMIT and value < INT32_LIMIT


static func script_point_or_null(x: Variant, y: Variant) -> Variant:
	if not (x is int or x is float) or not (y is int or y is float):
		return null
	var fx := float(x)
	var fy := float(y)
	if not fits_int32(fx) or not fits_int32(fy):
		return null
	return Vector2i(int(fx), int(fy))


static func rounded_point_or_zero(point: Vector2) -> Vector2i:
	var x := roundf(point.x)
	var y := roundf(point.y)
	if not fits_int32(x) or not fits_int32(y):
		return Vector2i.ZERO
	return Vector2i(int(x), int(y))
