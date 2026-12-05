extends "res://tests/native_save_slot_layout_smoke.gd"
## NormalSave must store the authored Window draw, not a transparent sprite.

func _exercise(game: String) -> String:
	var error := await super._exercise(game)
	if not error.is_empty():
		return error
	var result: Dictionary = player.host.load_thumbnail_image("Save001.dat")
	var thumb := result.get("image") as Image
	if not bool(result.get("ok", false)) or thumb == null or thumb.get_size() != Vector2i(120, 90):
		return "authored Save.ThumbnailImage did not write a 120×90 picture"
	var alphas := [thumb.get_pixel(8, 8).a, thumb.get_pixel(60, 45).a, thumb.get_pixel(110, 80).a]
	for alpha: float in alphas:
		if alpha < 0.95:
			return "authored save reads the visible Window, not an empty bitmap"
	if thumb.get_pixel(8, 8).is_equal_approx(thumb.get_pixel(60, 45)):
		return "authored Window thumbnail unexpectedly has no scene color variation"
	print("PASS original numbered save: 120×90 visible Window capture (software text/effect omissions still apply)")
	return ""
