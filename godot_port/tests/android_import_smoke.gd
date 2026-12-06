extends SceneTree

const Importer = preload("res://scripts/android_game_import.gd")
const ImportScreen = preload("res://scripts/android_import_screen.gd")
const Support = preload("res://tests/test_support.gd")


class TestImporter extends Importer:
	var library: String
	var cancel_after_first_chunk := false

	func _library_root() -> String:
		return library

	func _report_progress(completed: int, total: int, relative: String) -> void:
		super._report_progress(completed, total, relative)
		if completed > 0 and cancel_after_first_chunk:
			cancel()


func _initialize() -> void:
	call_deferred("_run")


func _run() -> void:
	var test_root := Support.new_save_dir("android_import")
	var exit_code := await _verify(test_root)
	if not Support.remove_test_saves(test_root):
		push_error("ANDROID_IMPORT FAIL: safe test cleanup failed")
		exit_code = 1
	quit(exit_code)


func _verify(test_root: String) -> int:
	var source := test_root.path_join("read-only-source")
	var another_source := test_root.path_join("replacement-source")
	var library := test_root.path_join("library")
	var active := library.path_join(Importer.ACTIVE)
	var incoming := library.path_join(Importer.INCOMING)
	var previous := library.path_join(Importer.PREVIOUS)
	var save := test_root.path_join("saves/Save001.dat")
	if not (_write_fixture(source, 0x55) and _write_fixture(another_source, 0xaa) and _write(save, PackedByteArray([0x81]))):
		return _fail("failed to create test files")
	var first_hash := FileAccess.get_sha256(source.path_join("data1.noa"))
	if not Importer.accepts_tree_uri("content://provider/tree/primary%3AGame") or Importer.accepts_tree_uri("content://provider/document/17"):
		return _fail("accepts directories only")
	if Importer.selected_child("content://provider/tree/primary%3AGame", "system/yosuga.csx") != "content://provider/tree/primary%3AGame#system/yosuga.csx":
		return _fail("must preserve Android URI spelling and use the documented child syntax")

	var screen := ImportScreen.new()
	root.add_child(screen)
	screen._directory_selected(false, PackedStringArray(), 0)
	if not screen._choose.visible or not screen._status.text.is_empty():
		return _fail("canceling the picker must leave the screen ready to try again")
	screen._directory_selected(true, PackedStringArray(["content://provider/document/not-a-folder"]), 0)
	if screen._copy_thread != null or screen._status.text.is_empty():
		return _fail("document or invalid picker data must not start an import")
	screen.queue_free()

	var runner := TestImporter.new()
	runner.library = library
	var result := runner.run(source)
	if not result.get("ok", false) or str(result.get("root", "")) != active or not result.get("has_opening", false):
		return _fail("first import failed: %s" % result)
	if Importer._locate_installed_root(library) != active or FileAccess.get_sha256(active.path_join("data1.noa")) != first_hash:
		return _fail("copied input must be byte-identical and available for cold boot")
	if FileAccess.file_exists(active.path_join("Save001.dat")):
		return _fail("allowlist must not import original save files")

	var cancelled := TestImporter.new()
	cancelled.library = library
	cancelled.cancel_after_first_chunk = true
	var worker := Thread.new()
	if worker.start(cancelled.run.bind(another_source)) != OK:
		return _fail("could not start test worker")
	while worker.is_alive():
		await process_frame
	var cancelled_result: Dictionary = worker.wait_to_finish()
	if not cancelled_result.get("cancelled", false) or cancelled_result.get("ok", false) or DirAccess.dir_exists_absolute(incoming):
		return _fail("canceling during a real worker chunk must clean the temporary copy")
	if Importer._locate_installed_root(library) != active or FileAccess.get_sha256(active.path_join("data1.noa")) != first_hash:
		return _fail("a canceled replacement must preserve the last committed copy")

	if DirAccess.rename_absolute(active, previous) != OK:
		return _fail("could not create a simulated Android process death between renames")
	if not _write(incoming.path_join("data1.noa"), PackedByteArray([42])) or Importer._locate_installed_root(library) != previous:
		return _fail("cold boot must ignore partial files and recover the last committed slot")
	var replacement := TestImporter.new()
	replacement.library = library
	result = replacement.run(another_source)
	if not result.get("ok", false) or FileAccess.get_sha256(active.path_join("data1.noa")) == first_hash:
		return _fail("failed to replace the backup with a new complete active slot: %s" % result)

	# Refuse unforeseen data before deleting any known file in a scratch slot.
	if not _write(incoming.path_join(".unowned"), PackedByteArray([1])) or not _write(incoming.path_join("data1.noa"), PackedByteArray([2])):
		return _fail("could not create a foreign-file scratch sentinel")
	var refusal := TestImporter.new()
	refusal.library = library
	if refusal.run(source).get("ok", false) or not FileAccess.file_exists(incoming.path_join(".unowned")) or not FileAccess.file_exists(incoming.path_join("data1.noa")):
		return _fail("unexpected scratch files must cause refusal without partial deletion")
	if FileAccess.get_sha256(source.path_join("data1.noa")) != first_hash or FileAccess.get_file_as_bytes(save) != PackedByteArray([0x81]):
		return _fail("the caller's archive and independent saves must remain unchanged")
	print("ANDROID_IMPORT PASS: picker contract, bounded worker cancellation, atomic publish, interrupted publish recovery, unknown-file refusal, originals and saves unchanged")
	return 0


func _write_fixture(path: String, detail: int) -> bool:
	for relative: String in Importer.REQUIRED + Importer.OPTIONAL:
		if relative == "movie/opening.mei":
			continue
		var bytes := PackedByteArray()
		if relative.ends_with(".xml"):
			bytes = "<Input />".to_utf8_buffer()
		else:
			bytes.resize(64)
			bytes.fill(0)
			var signature := "456e7469731a0000".hex_decode()
			for i in range(signature.size()):
				bytes[i] = signature[i]
			var id := 0x02000400
			var marker := "ERISA-Archive file"
			if relative.ends_with(".csx"):
				id = 0xffffffff
				marker = "Cotopha Image file"
			elif relative.ends_with(".mei"):
				id = 0x03000100
				marker = "Moving Entis Image file"
			bytes.encode_u32(8, id)
			var marker_bytes := marker.to_ascii_buffer()
			for i in range(marker_bytes.size()):
				bytes[16 + i] = marker_bytes[i]
			bytes.append(detail)
		if not _write(path.path_join(relative), bytes):
			return false
	return _write(path.path_join("Save001.dat"), PackedByteArray([1, 2, 3]))


func _write(path: String, contents: PackedByteArray) -> bool:
	if DirAccess.make_dir_recursive_absolute(path.get_base_dir()) != OK:
		return false
	var file := FileAccess.open(path, FileAccess.WRITE)
	return file != null and file.store_buffer(contents)


func _fail(message: String) -> int:
	push_error("ANDROID_IMPORT FAIL: " + message)
	return 1
