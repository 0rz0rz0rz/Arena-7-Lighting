#!/usr/bin/env python3
"""SteelSeries Arena 7 USB RGB control over Linux hidraw. Stdlib only.

Protocol reverse-engineered from the MIT-licensed Prismatic project:
  64-byte output report: byte0 = report id 0x06, byte1 = command 0xA1
  (static colors), then 4 zones of 6 bytes at offset 2:
  [R][G][B][0x01][0x1E][brightness 0..10].
  Zone order: 0=left-base, 1=left-rear, 2=right-base, 3=right-rear.
  Byte 26 = 0x0F terminator, all other padding zero.

Exit codes: 0 ok, 1 device not found, 2 permission denied.
"""

import argparse
import glob
import os
import sys
import time

VIDPID = "1038:1A00"
REPORT_ID = 0x06
CMD_STATIC = 0xA1
FRAME_LEN = 64
ZONE_OFFSET = 2
ZONE_SIZE = 6
ZONE_COUNT = 4
TERMINATOR_POS = 26
TERMINATOR = 0x0F
# usage page 0xFFC0 in a report descriptor shows up as the byte sequence
# 06 c0 ff; only the lighting interface carries it.
LIGHTING_MAGIC = b"\x06\xc0\xff"
DEFAULT_BRIGHTNESS = 8
PROBE_INTERVAL = 1.5


def _major_minor(dev_file):
    with open(dev_file) as fh:
        text = fh.read().strip()
    major, _, minor = text.partition(":")
    return int(major), int(minor)


def find_hidraw():
    """Return (path, device_name) of the hidraw node of the lighting
    interface, scanning sysfs so the hidraw number can change across boots:
    pick the 1038:1A00 device whose report descriptor carries usage page
    0xFFC0, then match its major:minor against /dev/hidraw*.
    (None, None) if not found."""
    dev_pattern = "/sys/bus/hid/devices/*:%s.*/" % VIDPID
    for dev_dir in sorted(glob.glob(dev_pattern)):
        desc_path = os.path.join(dev_dir, "report_descriptor")
        try:
            with open(desc_path, "rb") as fh:
                if LIGHTING_MAGIC not in fh.read():
                    continue
        except OSError:
            continue
        for hidraw_dir in sorted(glob.glob(os.path.join(dev_dir, "hidraw", "*"))):
            dev_file = os.path.join(hidraw_dir, "dev")
            try:
                target = _major_minor(dev_file)
            except (OSError, ValueError):
                continue
            name = os.path.basename(hidraw_dir)
            path = os.path.join("/dev", name)
            try:
                st = os.stat(path)
            except OSError:
                continue
            if (os.major(st.st_rdev), os.minor(st.st_rdev)) == target:
                return path, name
    return None, None


def build_frame(zones, brightness):
    """zones: list of 4 (R, G, B) tuples. Returns the 64-byte report."""
    buf = bytearray(FRAME_LEN)
    buf[0] = REPORT_ID
    buf[1] = CMD_STATIC
    for i, (r, g, b) in enumerate(zones):
        off = ZONE_OFFSET + i * ZONE_SIZE
        buf[off] = r
        buf[off + 1] = g
        buf[off + 2] = b
        buf[off + 3] = 0x01
        buf[off + 4] = 0x1E
        buf[off + 5] = brightness
    buf[TERMINATOR_POS] = TERMINATOR
    return bytes(buf)


def print_frame(frame, label):
    print("%s: %s" % (label, " ".join("%02x" % b for b in frame)))


def send(path, frame, label):
    print_frame(frame, label)
    with open(path, "wb") as fh:
        fh.write(frame)


def parse_color(text):
    try:
        parts = [int(p) for p in text.split(",")]
    except ValueError:
        raise argparse.ArgumentTypeError("color must be R,G,B integers")
    if len(parts) != 3 or any(not 0 <= p <= 255 for p in parts):
        raise argparse.ArgumentTypeError("color must be R,G,B with 0..255")
    return tuple(parts)


def build_parser():
    # --dry-run lives on the subparsers too, so it works before AND after
    # the subcommand; SUPPRESS keeps the subparser default from clobbering
    # a flag set at the top level.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--dry-run", action="store_true",
                        default=argparse.SUPPRESS,
                        help="print frames only, do not open the device")
    parser = argparse.ArgumentParser(
        description="SteelSeries Arena 7 RGB lighting over hidraw",
        parents=[common])
    sub = parser.add_subparsers(dest="command")

    sub.add_parser("probe", parents=[common],
                   help="cycle red, green, blue, then off")

    p_set = sub.add_parser("set", parents=[common], help="static color")
    p_set.add_argument("rgb", nargs="*", type=int, metavar="R G B",
                       help="one color for all zones")
    p_set.add_argument("--left", type=parse_color, metavar="R,G,B",
                       help="color for the left speaker (base+rear)")
    p_set.add_argument("--right", type=parse_color, metavar="R,G,B",
                       help="color for the right speaker (base+rear)")
    p_set.add_argument("--brightness", type=int, default=DEFAULT_BRIGHTNESS,
                       help="0..10 (default 8)")

    sub.add_parser("off", parents=[common], help="all zones black, brightness 0")
    return parser


def resolve_zones(args):
    brightness = args.brightness
    if not 0 <= brightness <= 10:
        raise SystemExit("brightness must be 0..10")
    if args.left or args.right:
        left = args.left or (0, 0, 0)
        right = args.right or (0, 0, 0)
        # zone order: left-base, left-rear, right-base, right-rear
        zones = [left, left, right, right]
        return zones, brightness
    if len(args.rgb) == 3:
        if any(not 0 <= v <= 255 for v in args.rgb):
            raise SystemExit("R G B must be 0..255")
        zones = [(args.rgb[0], args.rgb[1], args.rgb[2])] * ZONE_COUNT
        return zones, brightness
    raise SystemExit("'set' needs either R G B or --left/--right")


def main():
    parser = build_parser()
    args = parser.parse_args()
    if args.command is None:
        parser.print_help()
        return 1

    if args.command == "probe":
        frames = [
            ("red", build_frame([(255, 0, 0)] * ZONE_COUNT, DEFAULT_BRIGHTNESS)),
            ("green", build_frame([(0, 255, 0)] * ZONE_COUNT, DEFAULT_BRIGHTNESS)),
            ("blue", build_frame([(0, 0, 255)] * ZONE_COUNT, DEFAULT_BRIGHTNESS)),
            ("off", build_frame([(0, 0, 0)] * ZONE_COUNT, 0)),
        ]
    elif args.command == "off":
        frames = [("off", build_frame([(0, 0, 0)] * ZONE_COUNT, 0))]
    else:  # set
        zones, brightness = resolve_zones(args)
        frames = [("set", build_frame(zones, brightness))]

    if getattr(args, "dry_run", False):
        for label, frame in frames:
            print_frame(frame, label)
        return 0

    path, name = find_hidraw()
    if path is None:
        print("Arena 7 lighting interface not found (%s); check 'lsusb' / "
              "hidraw sysfs" % VIDPID, file=sys.stderr)
        return 1
    print("using %s (%s)" % (path, name))

    try:
        for i, (label, frame) in enumerate(frames):
            if i > 0 and args.command == "probe":
                time.sleep(PROBE_INTERVAL)
            send(path, frame, label)
    except PermissionError:
        print("permission denied on %s: run with sudo, or install the udev "
              "rule (see README)" % path, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
