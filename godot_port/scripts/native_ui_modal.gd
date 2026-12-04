extends RefCounted
## UI contract for original CSX dialogs that share one HostWindow.
## A missing registration is deliberately not treated as a modal.

const WINDOW_INPUT: StringName = &"window"
const FILTER_INPUT: StringName = &"filter"

const STORY_MENU := {
	"ID_CONFIG": "ConfigWindow::run",
	"ID_HISTORY": "HistoryWindow::run",
	"ID_SAVE": "LoadSaveWindow::run",
	"ID_LOAD": "LoadSaveWindow::run",
}

const MODALS := {
	"ConfigWindow::run": {
		"pages": ["ID_PAGE_CONFIG"], "cancel_input": WINDOW_INPUT, "cancel_key": 2,
	},
	"ConfigWindow::voiceDetails": {
		"pages": ["ID_PAGE_VOICE_DETAILS"], "cancel_input": FILTER_INPUT, "cancel_key": 5,
		"defer_active_exit": true,
	},
	"HistoryWindow::run": {
		"pages": ["ID_PAGE_HISTORY"], "cancel_input": FILTER_INPUT, "cancel_key": 5,
	},
	"LoadSaveWindow::run": {
		"pages": ["ID_PAGE_SAVE", "ID_PAGE_LOAD"], "cancel_input": FILTER_INPUT, "cancel_key": 5,
	},
	"Confirm": {
		"pages": ["ID_PAGE_CONFIRM"], "cancel_input": FILTER_INPUT, "cancel_key": 5,
	},
}


static func is_modal(frame_name: String) -> bool:
	return MODALS.has(frame_name)


static func pages(frame_name: String) -> Array:
	return MODALS.get(frame_name, {}).get("pages", [])


static func matches_surface(frame_name: String, sprite: Variant) -> bool:
	return pages(frame_name).has(sprite.fields.get("form_page_id", ""))

static func contains_sprite(frame_name: String, sprite: Variant) -> bool:
	if not is_modal(frame_name):
		return true
	while sprite != null:
		if matches_surface(frame_name, sprite):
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

static func cancel_input(frame_name: String) -> StringName:
	return MODALS.get(frame_name, {}).get("cancel_input", &"")


static func cancel_key(frame_name: String) -> int:
	return MODALS.get(frame_name, {}).get("cancel_key", -1)


static func defers_active_exit(frame_name: String, page_id: String) -> bool:
	# Changes the point at which CSX resumes after DetachSprite. Opt in
	# only for a witnessed immediate detach during an authored fade.
	return bool(MODALS.get(frame_name, {}).get("defer_active_exit", false)) and pages(frame_name).has(page_id)
