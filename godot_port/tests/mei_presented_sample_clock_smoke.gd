# SPDX-License-Identifier: GPL-3.0-or-later
extends SceneTree

const Clock = preload("res://scripts/mei_presented_sample_clock.gd")


func _initialize() -> void:
	var clock := Clock.new()
	clock.reset(0.0, 0)
	var previous := 0
	var raw_skips := 0
	var smooth_skips := 0
	var raw_previous := 0
	# Bounded 92.9ms mixer bursts and 120Hz scene wakes. The displayed
	# source frontier may trail the confirmed value, but must not lead it.
	for t in range(8333, 3000000, 8333):
		@warning_ignore("integer_division")
		var confirmed := float(t / 92879) * 4096.0 / 44100.0
		var seconds := clock.advance(confirmed, t)
		var next := floori(seconds / 0.050)
		var raw := floori(confirmed / 0.050)
		if seconds > confirmed or next < previous:
			printerr("FAIL presented clock exceeded confirmed samples or moved backward")
			quit(1)
			return
		if raw > raw_previous:
			raw_skips += raw - raw_previous - 1
		if next > previous:
			smooth_skips += next - previous - 1
		raw_previous = raw
		previous = next
	var held := clock.advance(2.972, 3000000)
	clock.hold(5400000)
	if clock.advance(2.972, 5400000) != held or raw_skips < 20 or smooth_skips != 0:
		printerr("FAIL burst scheduling or held interval", raw_skips, " ", smooth_skips)
		quit(1)
		return
	print("PASS confirmed source interpolation: old synthetic misses=", raw_skips, " bounded misses=", smooth_skips)
	quit(0)
