Mode: autonomous

# Plan: Arena 7 Lighting — real window identity (app id + title)

After a compaction: read this file and PLAN-inbox.md first, then continue at "Now".

## Goal
1. "can you give it a real title? not just python 3 in the 'umbriel window' overview?" → the Wayland app id falls back to argv0 ("python3"); set a real application name, desktop file name (app id) and window title in gui.py, for checkout and AppImage runs alike.

## Done when
- [x] gui.py sets applicationName "Arena 7 Lighting", desktopFileName "arena-7-lighting", and the window title "Arena 7 Lighting".
- [x] AppImage rebuilt from the patched tree; offscreen --selftest still exit 0.
- [x] User sees a real app id/title in the window overview (their eyes; we hand over the running app).
- [x] No commit (not requested).

## Steps
- [x] 1. Patch `arena-7-lighting/gui.py` (app name/desktopFileName/title in main + window), rebuild AppImage, selftest, launch for the user. Check: ast parse, selftest exit 0 + PNG, AppImage running.

## Now
Done: step 1 finished, user confirmed the overview, no commit. Archived after housekeeping.

## Running
- none — the AppImage test instance is gone: no /proc entry for 508019, 508031 or 511411 (checked 11:52).
- ambient.py pid 3193665 (arena-7-lighting.service, started 02:41) keeps running — the user's daemon, it predates this job.

## Waiting for you
- (none)

# Notes
- Step 1 check: `python3 -c "import ast; ast.parse(open('arena-7-lighting/gui.py').read())"` OK; `QT_QPA_PLATFORM=offscreen ARENA_SELFTEST_OUT=/tmp/opencode/title-selftest.png python3 arena-7-lighting/gui.py --selftest` exit 0, PNG 51399 bytes.
- Step 1 check: `nice taskset -c 0-7 bash appimage/build-appimage.sh` exit 0, dist AppImage re-stamped 11:48; relaunched via nohup, log /tmp/opencode/appimage-run3.log empty, gui.py pid 508031 alive.
- Window title was already set ("Arena 7 Lighting", gui.py line ~212); only app name/desktopFileName were added.
- Inbox filed (housekeeping): Step: done 1 — gui.py identity patch (setApplicationName/setDesktopFileName + existing title), AppImage rebuilt and relaunched for the user (wrapper pid 508019); old instance 500679/500688 already gone, nothing to kill.
