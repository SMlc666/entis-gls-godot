#!/usr/bin/env python3
"""Compare complete positive LOT/DCT sequences with the original Win32 SDK."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import tempfile

from compare import WIBO_BIN, check_pin
from inventory import Span, sections, unique_table
from witness_sdk_formats import FILTERS, playback, run

HERE = Path(__file__).resolve().parent


def verify_packets(media, witness):
    with media.open("rb") as source:
        root = unique_table(Span(source, 0, media.stat().st_size), 64)
        info = unique_table(root["Header"])["ImageInf"].unpack("<IIIIiiIIIIIIIIIII")
        packets = []
        for tag, body in sections(root["Stream"]):
            if tag not in ("ImageFrm", "DiffeFrm"):
                continue
            version, flags, encode, bits = body.unpack("<4B")
            expected_encode = 0 if info[1] == 5 and tag == "ImageFrm" else 1
            if (version, bits, encode) != (0x28, 8, expected_encode):
                raise ValueError("Original SDK LOT/DCT packet declaration changed")
            packets.append(dict(tag=tag, flags=flags, bytes=body.size))
        if list(info) != witness["info"] or packets != witness["pictures"]:
            raise ValueError("Original SDK stream structure changed")


def compare_port(candidate, media, flags, info, official, cwd, guard=False):
    route = ("--pure-dct",) if info[1] == 1 else ("--guarded-core",) if guard else ()
    command = (candidate, media, str(flags)) + route
    result = run(command, cwd, capture_output=True, check=True)
    frame_bytes = info[4] * abs(info[5]) * 3
    frames = official["frames"]
    view = memoryview(result.stdout)
    if len(view) != len(frames) * frame_bytes * 2:
        raise ValueError("Candidate emitted the wrong number of RGB surfaces")
    fail = []
    for i, picture in enumerate(frames):
        for j, plane in enumerate(("display", "reference")):
            at = (i * 2 + j) * frame_bytes
            have = hashlib.sha256(view[at:at + frame_bytes]).hexdigest()
            if have != picture[plane]:
                fail.append((i, plane, have))
    return fail


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("wibo", "generator", "oracle-player", "candidate", "work-root"):
        parser.add_argument(f"--{key}", type=lambda p: Path(p).resolve(strict=True), required=True)
    parser.add_argument("--diagnostic-portrait", action="store_true",
                        help="also verify known non-parity of valid 48×80 LOT and pure-DCT SDK controls")
    parser.add_argument("--guarded-core", action="store_true",
                        help="validate the explicit guarded core route, including portrait scope refusal")
    args = parser.parse_args()
    check_pin(args.wibo, WIBO_BIN)
    golden = json.loads((HERE / "reference_sdk_formats_v1.json").read_text())
    controls = [case for case in golden["cases"] if case["name"] in ("lot-rgb-411", "lot-rgb-444")]
    geometry = json.loads((HERE / "reference_sdk_lot_geometry_v1.json").read_text())["cases"]
    controls.extend(case for case in geometry
                    if not case.get("known_inexact_pictures") or args.diagnostic_portrait)
    if len(controls) != (12 if args.diagnostic_portrait else 8):
        raise ValueError("Expected eight parity controls, plus four optional diagnostics")
    failed = False
    with tempfile.TemporaryDirectory(dir=args.work_root, prefix="entis-lot-mixed-positive-") as scratch:
        for case in controls:
            work = Path(scratch) / case["name"]
            work.mkdir()
            (work / "sdk-profile.bin").write_bytes(struct.pack("<I", case["id"]))
            authored = run((args.wibo, args.generator), work, capture_output=True, check=True)
            if authored.stderr.decode("utf-8").strip() != case["name"]:
                raise ValueError("Original author selected a different fixture")
            media = work / "sdk-generated-media"
            check_pin(media, case["sha256"])
            verify_packets(media, case)
            if args.guarded_core and case["info"][1] == 5 and case.get("known_inexact_pictures"):
                rejected = run((args.candidate, media, "0", "--guarded-core"), work, capture_output=True)
                if rejected.returncode != 1 or rejected.stdout or b"landscape/square" not in rejected.stderr:
                    raise ValueError("Guarded LOT did not refuse the legitimate unqualified portrait")
                print(f"{case['name']}: guarded core cleanly excluded valid, unqualified portrait media")
                continue
            for flags in FILTERS:
                official = playback(case, flags, media, args, work)
                if official != case["profiles"][str(flags)]:
                    raise ValueError("Original sequential SDK reference changed")
                failures = compare_port(args.candidate, media, flags, case["info"], official, work,
                                        guard=args.guarded_core)
                known = [(i, surface) for i in case.get("known_inexact_pictures", [])
                         for surface in ("display", "reference")]
                if [(i, surface) for i, surface, _ in failures] != known:
                    print(f"{case['name']} flags={flags}: UNEXPECTED comparison {failures}")
                    failed = True
                elif known:
                    print(f"{case['name']} flags={flags}: portrait gap confirmed "
                          f"(only DCT delta indices {case['known_inexact_pictures']} are inexact)")
                else:
                    width, height = case["info"][4], abs(case["info"][5])
                    print(f"{case['name']} {width}×{height} flags={flags}: "
                          "7/7 stored display + reference RGB exact")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
