extends RefCounted
## Input scope follows live original sprite instances, never page names.

# Compare the original sprite instance, not matching page names or geometry.
static func accepts_input(surface: Variant, sprite: Variant) -> bool:
	if surface == null:
		return false
	while sprite != null:
		if not sprite.is_locally_input_enabled():
			return false
		if sprite == surface:
			var ancestor = sprite.parent_sprite
			while ancestor != null:
				if ancestor.has_window_exit_input_guard():
					return false
				ancestor = ancestor.parent_sprite
			return true
		sprite = sprite.parent_sprite
	return false


static func subtree_has_surface(surface: Variant, sprite: Variant) -> bool:
	if surface == null:
		return false
	while surface != null:
		if surface == sprite:
			return true
		surface = surface.parent_sprite
	return false

