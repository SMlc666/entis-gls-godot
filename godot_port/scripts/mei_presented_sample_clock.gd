# SPDX-License-Identifier: GPL-3.0-or-later
extends RefCounted
## Gently schedule presentation against samples already dequeued by the
## generator. The mixer takes a burst; it doesn't make two authored pictures
## simultaneously due. Never interpolate beyond confirmed source samples.

var _seconds := 0.0
var _confirmed_seconds := 0.0
var _last_usec := -1


func reset(position: float, now_usec: int) -> void:
	_seconds = position
	_confirmed_seconds = position
	_last_usec = now_usec


func hold(now_usec: int) -> void:
	# Pauses and underruns do not mint wall-clock credit.
	_last_usec = now_usec


func advance(confirmed_seconds: float, now_usec: int) -> float:
	_confirmed_seconds = maxf(_confirmed_seconds, confirmed_seconds)
	if _last_usec >= 0:
		var seconds_elapsed := float(maxi(0, now_usec - _last_usec)) / 1000000.0
		_seconds = minf(_confirmed_seconds, _seconds + seconds_elapsed)
	_last_usec = now_usec
	return _seconds
