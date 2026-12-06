extends RefCounted
## Import allowlisted game inputs into an app-private slot; the picked folder
## is a read-only source, never the working directory or the save location.

const REQUIRED := [
	"data1.noa", "data2.noa", "sound.noa", "voice.noa",
	"system/frame.noa", "system/option.noa", "system/title.noa", "system/yosuga.csx",
]
const OPTIONAL := ["system/input.xml", "opening.mei", "movie/opening.mei"]
const LIBRARY := "user://entis-import"
const ACTIVE := "active"
const INCOMING := "incoming"
const PREVIOUS := "previous"
const CHUNK_BYTES := 1024 * 1024
const MAX_IMPORT_BYTES := 16 * 1024 * 1024 * 1024
const STORAGE_RESERVE_BYTES := 16 * 1024 * 1024
const ENTIS_SIGNATURE := "456e7469731a0000"

var _cancelled := false
var _completed := 0
var _total := 0
var _current_file := ""
var _progress_mutex := Mutex.new()


static func selected_child(root: String, relative: String) -> String:
	# Android DisplayServer's native folder picker returns a SAF tree URI,
	# not a filesystem directory. Godot's URI backend resolves the # suffix.
	if root.begins_with("content://"):
		return root + "#" + relative
	return root.path_join(relative)


static func accepts_tree_uri(uri: String) -> bool:
	return uri.begins_with("content://") and uri.find("/tree/") > 10 and not uri.contains("#")


static func _known_source_paths(relative: String) -> Array[String]:
	var candidates: Array[String] = [relative]
	if relative.begins_with("system/"):
		candidates.append(relative.get_file())
	return candidates


static func _open_source(root: String, relative: String) -> FileAccess:
	for candidate in _known_source_paths(relative):
		var file := FileAccess.open(selected_child(root, candidate), FileAccess.READ)
		if file != null:
			return file
	return null


static func _check_header(file: FileAccess, relative: String) -> bool:
	if relative.get_extension() == "xml":
		return file.get_length() > 0
	if file.get_length() < 64 or file.get_buffer(8).hex_encode() != ENTIS_SIGNATURE:
		return false
	var id := file.get_32()
	file.get_32() # reserved
	var marker := file.get_buffer(40).get_string_from_ascii()
	match relative.get_extension():
		"noa":
			return id == 0x02000400 and marker.begins_with("ERISA-Archive file")
		"csx":
			return id == 0xffffffff and marker.begins_with("Cotopha Image file")
		"mei":
			return id == 0x03000100 and marker.begins_with("Moving Entis Image")
	return false


static func is_usable_root(root: String) -> bool:
	if root.is_empty():
		return false
	for relative: String in REQUIRED:
		var file := _open_source(root, relative)
		if file == null or not _check_header(file, relative):
			return false
	return true


static func installed_root() -> String:
	return _locate_installed_root(LIBRARY)


static func _locate_installed_root(library: String) -> String:
	# PREVIOUS may still be available if Android killed the process between
	# the two atomic slot renames. No content is ever read from INCOMING.
	for name: String in [ACTIVE, PREVIOUS]:
		var path := library.path_join(name)
		if _slot_is_local(library, name) and is_usable_root(path):
			return path
	return ""


static func _slot_is_local(library: String, slot: String) -> bool:
	# A slot is app-owned; reject links rather than following one when opening
	# or cleaning it. Callers pass only constants rooted under user://.
	var parent := DirAccess.open(library.get_base_dir())
	if parent == null or parent.is_link(library.get_file()):
		return false
	var base := DirAccess.open(library)
	if base == null:
		return not DirAccess.dir_exists_absolute(library) and not FileAccess.file_exists(library)
	if base.is_link(slot):
		return false
	var slot_dir := DirAccess.open(library.path_join(slot))
	if slot_dir == null:
		return not base.dir_exists(slot) and not base.file_exists(slot)
	for subdir: String in ["system", "movie"]:
		if slot_dir.is_link(subdir):
			return false
		var nested := DirAccess.open(library.path_join(slot).path_join(subdir))
		if nested != null:
			for relative: String in REQUIRED + OPTIONAL:
				if relative.get_base_dir() == subdir and nested.is_link(relative.get_file()):
					return false
	# Include supported flat-layout lookups so no path escapes during validation.
	for relative: String in REQUIRED + OPTIONAL:
		if slot_dir.is_link(relative.get_file()):
			return false
	return true


static func _clear_slot(library: String, slot: String) -> bool:
	if slot != INCOMING and slot != PREVIOUS:
		return false
	if not _slot_is_local(library, slot):
		return false
	var path := library.path_join(slot)
	if not DirAccess.dir_exists_absolute(path):
		return true
	# Before unlinking anything, reject unexpected contents. These two
	# directories are importer-owned, but accidental external files must be
	# left entirely alone rather than partially deleting a foreign directory.
	if not _contains_only_import_files(path, ""):
		return false
	for subdir: String in ["system", "movie"]:
		var nested := path.path_join(subdir)
		if DirAccess.dir_exists_absolute(nested) and not _contains_only_import_files(nested, subdir):
			return false
	for relative: String in REQUIRED + OPTIONAL:
		var item := path.path_join(relative)
		if FileAccess.file_exists(item) and DirAccess.remove_absolute(item) != OK:
			return false
	for subdir: String in ["system", "movie"]:
		var nested := path.path_join(subdir)
		if DirAccess.dir_exists_absolute(nested) and DirAccess.remove_absolute(nested) != OK:
			return false
	return DirAccess.remove_absolute(path) == OK


static func _contains_only_import_files(path: String, relative_dir: String) -> bool:
	var dir := DirAccess.open(path)
	if dir == null:
		return false
	dir.include_hidden = true
	for name: String in dir.get_files():
		if not relative_dir.path_join(name) in REQUIRED + OPTIONAL:
			return false
	for child: String in dir.get_directories():
		if not relative_dir.is_empty() or child not in ["system", "movie"]:
			return false
	return true


func _library_root() -> String:
	return LIBRARY


func cancel() -> void:
	_progress_mutex.lock()
	_cancelled = true
	_progress_mutex.unlock()


func progress() -> Dictionary:
	_progress_mutex.lock()
	var result := {"cancelled": _cancelled, "completed": _completed, "total": _total, "file": _current_file}
	_progress_mutex.unlock()
	return result


func _is_cancelled() -> bool:
	_progress_mutex.lock()
	var value := _cancelled
	_progress_mutex.unlock()
	return value


func _report_progress(completed: int, total: int, relative: String) -> void:
	_progress_mutex.lock()
	_completed = completed
	_total = total
	_current_file = relative
	_progress_mutex.unlock()


func _failure(reason: String, cleanup := false) -> Dictionary:
	if cleanup:
		_clear_slot(_library_root(), INCOMING)
	return {"ok": false, "reason": reason, "cancelled": _is_cancelled()}


func run(source_root: String) -> Dictionary:
	if source_root.is_empty() or (source_root.begins_with("content://") and not accepts_tree_uri(source_root)):
		return _failure("请选择解压后的游戏目录。")
	if _is_cancelled():
		return _failure("已取消导入。")
	var available: Dictionary = {}
	var total := 0
	var missing: Array[String] = []
	var has_opening := false
	for relative: String in REQUIRED + OPTIONAL:
		if _is_cancelled():
			return _failure("已取消导入。")
		# The two paths are alternatives; do not copy the same opening twice.
		if relative == "movie/opening.mei" and has_opening:
			continue
		var file := _open_source(source_root, relative)
		if file == null:
			if relative in REQUIRED:
				missing.append(relative)
			continue
		var length := file.get_length()
		if not _check_header(file, relative):
			return _failure("该文件为空、未下载到本机或格式不正确：%s" % relative)
		if length > MAX_IMPORT_BYTES - total:
			return _failure("资源总量超过导入上限。请核对选择的原版目录。")
		if relative.get_extension() == "mei":
			has_opening = true
		total += length
		available[relative] = length
	if not missing.is_empty():
		return _failure("缺少原版资源：%s\n请选择包含 data1.noa 和 system 文件夹的上一级目录。" % ", ".join(missing))
	_report_progress(0, total, "")
	var library := _library_root()
	if not _slot_is_local(library, ACTIVE) or not _slot_is_local(library, PREVIOUS):
		return _failure("应用资源目录不可用；原版目录和存档均未改动。")
	if not _clear_slot(library, INCOMING):
		return _failure("无法整理上次未完成的应用内副本。")
	var staging := library.path_join(INCOMING)
	if DirAccess.make_dir_recursive_absolute(staging) != OK:
		return _failure("无法创建应用内资源目录。")
	var dir := DirAccess.open(staging)
	if dir == null:
		return _failure("无法访问应用内资源目录。", true)
	var free := dir.get_space_left()
	if free > 0 and free < total + STORAGE_RESERVE_BYTES:
		return _failure("可用空间不足；还需为应用内副本留出约 %.2f GiB。" % (float(total + STORAGE_RESERVE_BYTES) / 1073741824.0), true)
	var completed := 0
	for relative: String in available:
		if _is_cancelled():
			return _failure("已取消导入。", true)
		_report_progress(completed, total, relative)
		var dst := staging.path_join(relative)
		if DirAccess.make_dir_recursive_absolute(dst.get_base_dir()) != OK:
			return _failure("无法创建文件目录：%s" % relative, true)
		var source := _open_source(source_root, relative)
		var length: int = available[relative]
		if source == null or source.get_length() != length or not _check_header(source, relative):
			return _failure("所选资源在导入时变更或无法读取：%s" % relative, true)
		source.seek(0)
		var target := FileAccess.open(dst, FileAccess.WRITE)
		if target == null:
			return _failure("无法创建资源副本：%s" % relative, true)
		var remaining := length
		var copy_error := ""
		while remaining > 0:
			if _is_cancelled():
				copy_error = "已取消导入。"
				break
			var count := mini(remaining, CHUNK_BYTES)
			var buffer := source.get_buffer(count)
			if buffer.size() != count:
				copy_error = "未能完整读取所选文件：%s" % relative
				break
			if not target.store_buffer(buffer):
				copy_error = "写入失败；请检查设备可用空间：%s" % relative
				break
			remaining -= count
			completed += count
			_report_progress(completed, total, relative)
		if copy_error.is_empty():
			target.flush()
			if target.get_error() != OK or target.get_length() != length:
				copy_error = "未能完整保存文件：%s" % relative
		target.close()
		source.close()
		if not copy_error.is_empty():
			return _failure(copy_error, true)
	if _is_cancelled():
		return _failure("已取消导入。", true)
	var active := library.path_join(ACTIVE)
	var previous := library.path_join(PREVIOUS)
	if DirAccess.dir_exists_absolute(active):
		if not _clear_slot(library, PREVIOUS) or DirAccess.rename_absolute(active, previous) != OK:
			return _failure("无法替换原有应用内副本；存档未改动。", true)
	if DirAccess.rename_absolute(staging, active) != OK:
		if DirAccess.dir_exists_absolute(previous):
			DirAccess.rename_absolute(previous, active)
		return _failure("无法完成导入；原版目录和存档均未改动。", true)
	# The new slot is now visible to cold boot. An older complete copy can be
	# discarded without ever touching user://game or the separate save folder.
	_clear_slot(library, PREVIOUS)
	return {"ok": true, "root": active, "has_opening": has_opening}
