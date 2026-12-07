#!/usr/bin/env python3
"""TV-remote (HDMI-CEC) key input → kiosk controller.

The kernel maps CEC remote keys from the TV to a standard input device
(/dev/input/event0 = vc4-hdmi-0, HDMI0). This reads key presses and forwards
them to the controller's /remote_key endpoint, which navigates the /display
live-channel list (arrows/OK) or returns home (Back/Exit).

Key forwarding only happens while the Pi is the TV's active source; the power
monitor asserts that on boot / TV-on.
"""
import fcntl
import glob
import os
import select
import struct
import time
import urllib.request

EVIOCGRAB = 0x40044590  # grab the input device exclusively



def cec_input_dev():
    """CEC key input of the HDMI port the TV is plugged into (vc4-hdmi-N)."""
    for status in sorted(glob.glob("/sys/class/drm/card*-HDMI-A-*/status")):
        if open(status).read().strip() == "connected":
            name = "vc4-hdmi-%d" % (int(status.split("HDMI-A-")[1].split("/")[0]) - 1)
            for ev in glob.glob("/sys/class/input/event*"):
                if open(ev + "/device/name").read().strip() == name:
                    return "/dev/input/" + os.path.basename(ev)
    return "/dev/input/event0"

URL = "http://localhost:8080/remote_key?key="
# Linux input key codes the Samsung remote emits over CEC:
MAP = {
    103: "up", 108: "down", 105: "left", 106: "right",
    352: "ok", 28: "ok", 96: "ok", 353: "ok",       # OK / Enter variants
    174: "back", 158: "back", 1: "back", 14: "back",  # Exit / Back / Esc
}
OK_CODES = {352, 28, 96, 353}  # held >LONG_PRESS -> toggle printer-cam PiP
LONG_PRESS = 0.55  # seconds; a short OK still means "ok"
SZ = struct.calcsize("llHHi")  # input_event on 64-bit: 24 bytes


def send(key):
    try:
        urllib.request.urlopen(URL + key, timeout=4).read()
    except Exception:  # noqa: BLE001
        pass


def main():
    while True:
        try:
            dev = cec_input_dev()
            fd = os.open(dev, os.O_RDONLY)
        except OSError:
            time.sleep(5)
            continue
        # Grab the device exclusively so the compositor (labwc) doesn't ALSO
        # forward these keys to Chromium — otherwise every press arrives twice
        # (our CDP injection + labwc's native keyboard forwarding).
        try:
            fcntl.ioctl(fd, EVIOCGRAB, 1)
        except OSError:
            pass
        ok_press_t = None  # monotonic time the OK key went down (None = up)
        ok_fired = False   # long-press already sent while still held
        try:
            while True:
                if not select.select([fd], [], [], 5)[0]:
                    if cec_input_dev() != dev:  # cable moved to the other port
                        break
                    continue
                data = os.read(fd, SZ)
                if len(data) < SZ:
                    break
                _, _, etype, code, val = struct.unpack("llHHi", data)
                if etype != 1:  # EV_KEY only
                    continue
                if code in OK_CODES:
                    # Defer OK: short press -> "ok" (info / select), long press
                    # (held >= LONG_PRESS) -> "pip_toggle". Fires early on
                    # autorepeat if the device emits it, else on release.
                    if val == 1:
                        ok_press_t = time.monotonic()
                        ok_fired = False
                    elif val == 2:  # autorepeat = still held
                        if (not ok_fired and ok_press_t is not None
                                and time.monotonic() - ok_press_t >= LONG_PRESS):
                            send("pip_toggle")
                            ok_fired = True
                    elif val == 0:  # release
                        if not ok_fired and ok_press_t is not None:
                            held = time.monotonic() - ok_press_t
                            send("pip_toggle" if held >= LONG_PRESS else "ok")
                        ok_press_t = None
                        ok_fired = False
                elif val == 1 and code in MAP:  # other keys: act on press
                    send(MAP[code])
        except OSError:
            pass
        finally:
            try:
                os.close(fd)
            except OSError:
                pass
        time.sleep(2)  # device vanished (HDMI replug) — retry


if __name__ == "__main__":
    main()
