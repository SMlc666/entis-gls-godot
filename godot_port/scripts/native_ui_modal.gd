extends RefCounted
## UI contract for original CSX dialogs that share one HostWindow.
## A missing registration is deliberately not treated as a modal.

const STORY_MENU := {
	"ID_CONFIG": "ConfigWindow::run",
	"ID_HISTORY": "HistoryWindow::run",
	"ID_SAVE": "LoadSaveWindow::run",
	"ID_LOAD": "LoadSaveWindow::run",
}

const MODALS := {
	"ConfigWindow::run": {
		"pages": ["ID_PAGE_CONFIG"], "cancel_index": 5,
	},
	"ConfigWindow::voiceDetails": {
		"pages": ["ID_PAGE_VOICE_DETAILS"], "cancel_index": 5,
		"defer_active_exit": true,
	},
	"HistoryWindow::run": {
		"pages": ["ID_PAGE_HISTORY"], "cancel_index": 5,
	},
	"LoadSaveWindow::run": {
		"pages": ["ID_PAGE_SAVE", "ID_PAGE_LOAD"], "cancel_index": 5,
	},
	"Confirm": {
		"pages": ["ID_PAGE_CONFIRM"], "cancel_index": 5,
	},
}


static func is_modal(frame_name: String) -> bool:
	return MODALS.has(frame_name)


static func pages(frame_name: String) -> Array:
	return MODALS.get(frame_name, {}).get("pages", [])


static func matches_surface(frame_name: String, sprite: Variant) -> bool:
	return pages(frame_name).has(sprite.fields.get("form_page_id", ""))

# The authored form starts a new input scope. Its own Enable tree is
# authoritative. A disabled *outer layout container* does not disable that
# form; a live exit guard outside it still prevents taking input.
static func accepts_input(frame_name: String, sprite: Variant) -> bool:
	while sprite != null:
		if not sprite.is_locally_input_enabled():
			return false
		if matches_surface(frame_name, sprite):
			var ancestor = sprite.parent_sprite
			while ancestor != null:
				if ancestor.has_window_exit_input_guard():
					return false
				ancestor = ancestor.parent_sprite
			return true
		sprite = sprite.parent_sprite
	return false


static func subtree_has_surface(frame_name: String, sprite: Variant) -> bool:
	if not is_modal(frame_name):
		return false
	return _subtree_has_page(pages(frame_name), sprite)


static func _subtree_has_page(allowed_pages: Array, sprite: Variant) -> bool:
	if allowed_pages.has(sprite.fields.get("form_page_id", "")):
		return true
	for child in sprite.children:
		if _subtree_has_page(allowed_pages, child):
			return true
	return false

static func cancel_index(frame_name: String) -> int:
	# This is an original InputFilter button index, not a Window bit mask.
	return MODALS.get(frame_name, {}).get("cancel_index", -1)


static func defers_active_exit(frame_name: String, page_id: String) -> bool:
	# Changes the point at which CSX resumes after DetachSprite. Opt in
	# only for a witnessed immediate detach during an authored fade.
	return bool(MODALS.get(frame_name, {}).get("defer_active_exit", false)) and pages(frame_name).has(page_id)


## Confirm authors a foreground group and its black veil as separate
## HostWindow roots at the same depth. Bind the relation to the live script's
## original objects, not to a color, alpha, dimensions, or a global tie rule.
static func put_confirm_veil_behind_dialog(frame: Variant, ordered_window_roots: Array) -> void:
	if frame == null or frame.name != "Confirm":
		return
	var veil: Variant = frame.get_local("sprBlack")
	var dialog: Variant = frame.get_local("sprBase")
	var form: Variant = frame.get_local("sprFrame")
	# During creation, failure, or teardown some locals may not be sprites or
	# may no longer be attached. Only a live, authored relation is reordered.
	if not (veil is Object and dialog is Object and form is Object):
		return
	var veil_index := ordered_window_roots.find(veil)
	var dialog_index := ordered_window_roots.find(dialog)
	if dialog_index < 0 or veil_index <= dialog_index:
		return
	if veil.z_order != dialog.z_order or not dialog.children.has(form) or not matches_surface("Confirm", form):
		return
	ordered_window_roots.remove_at(veil_index)
	ordered_window_roots.insert(dialog_index, veil)
