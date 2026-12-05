extends RefCounted
## UI contract for original CSX dialogs that share one HostWindow.
## A missing registration is deliberately not treated as a modal.

const STORY_MENU := {
	"ID_CONFIG": "ConfigWindow::run",
	"ID_HISTORY": "HistoryWindow::run",
	"ID_SAVE": "LoadSaveWindow::run",
	"ID_LOAD": "LoadSaveWindow::run",
}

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

