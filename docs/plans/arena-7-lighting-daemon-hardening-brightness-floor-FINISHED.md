# Plan: Arena 7 daemon hardening (USB-drop mitigation)

After a compaction or in a new session: read this file and PLAN-notes.md first, then continue at "Now".

## Goal

1. "something in your tool fucks up my system and disconnect/reconnect the arena 7 sound system, check some logs or whatever and see if you can fix it" — diagnosis in PLAN-notes.md; user picked via question tool: "Yes, harden the daemon — write-only-on-change + reconnect instead of crash-loop in ambient.py, with tests."
2. "okay, also make it so the lights never turn off completely, even when there is only black screen. the flashing on and of is anoying. keep them alway at min 30% ti begin with and see how it goes" (2026-12-23) — 30% brightness floor so lit zones never go fully dark.

## Done when

- [x] Static scene: exactly one frame written per device connection, not 60/s — test (7/7 green)
- [x] Device loss mid-run: daemon waits, reconnects, resumes; the process does not exit — test
- [x] --seconds deadline passing while the device is gone: clean exit 0, no hang, no traceback — test
- [x] Startup exit codes unchanged (1 not found, 2 permission); --no-device output unchanged — test
- [x] Black screen: every lit zone >= 30% brightness in the frame — test
- [x] Hue preserved when lifting; already-bright colors untouched; style "off" stays dark — test
- [x] Full suite green after the floor change: `python3 tests/run.py` (23/0/0)
- [x] Service live on new code: active/running, NRestarts=0, "using /dev/hidraw1" in journal, no crash lines 65 s after, start 21:12:05 newer than ambient.py mtime 21:10:33
- [ ] UNVERIFIED here: whether the USB drops actually stop — speaker firmware/hardware; needs hours of real use (Decision in notes)

## Steps

- [x] 1. Tests for the new behaviour: `tests/test_ambient_daemon.py`. Check: red as expected (4 behaviour fails for the right reason), guards pass — done
- [x] 2. Implementation in `arena-7-lighting/ambient.py`: skip byte-identical frames; on OSError wait (1 s poll) + reopen + resend; deadline-aware; guarded close. Check: 7/7 + suite 18/0/0 — done
- [x] 3. 30% brightness floor (goal 2): lit zones never below 30% brightness, black screen falls back to the zone color, "off" zones stay off; tests red-first. Check: 12/12 + suite 23/0/0 — done
- [x] 4. (main, no dispatch) Restart the service, live-verify. Check: active/running, NRestarts=0, journal "using /dev/hidraw1", mtime-vs-start OK — done

## Now

Done: steps 1-4 + housekeeping (doc fixes: both READMEs + the AGENTS.md bundle line). Archived after housekeeping, 2026-12-23. Waiting: real-world watch of the speaker drops.

## Running

- (none)

## Waiting for you

- Waiting: real-world watch — do the speaker drops stop now? Only you can notice (hours of normal use).