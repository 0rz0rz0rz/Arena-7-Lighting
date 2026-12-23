# Plan: AppImage 0.2.0 rebuild + GitHub release

After a compaction or in a new session: read this file, PLAN-notes.md and
PLAN-inbox.md first, then continue at "Now".

## Goal
1. User: "rebuild appimage and make a new release" — the bundle still
   ships the old sampler (pre-50/50 rewrite); the daemon already runs the
   new one.
2. User picked version 0.2.0 (question round 2026-12-23).

## Done when
- [ ] appimage/build-appimage.sh says version="0.2.0".
- [x] Build exits 0 and dist/Arena-7-Lighting-0.2.0-x86_64.AppImage exists.
- [x] Bundle check: offscreen --selftest exit 0 + PNG path; bundled
      sampler.py byte-identical to the repo's.
- [x] Version bump committed + pushed; annotated tag v0.2.0 pushed.
- [x] GitHub release v0.2.0 published (not draft) with the AppImage asset
      and notes in the v0.1.0 shape (intro, Download, Quick setup).

## Steps
- [x] 1. Bump version in appimage/build-appimage.sh 0.1.0 -> 0.2.0.
  Check: `grep -n 'version=' appimage/build-appimage.sh` shows 0.2.0.
- [x] 2. Rebuild: `nice taskset -c 0-7 bash appimage/build-appimage.sh`
  (log /tmp/opencode/appimage-020-build.log). Check: exit 0 and
  "Built dist/Arena-7-Lighting-0.2.0-x86_64.AppImage".
- [x] 3. Verify the bundle: offscreen --selftest
  (ARENA_SELFTEST_OUT=/tmp/opencode/appimage-020-selftest.png) exit 0 +
  PNG; --appimage-extract and diff the bundled sampler.py against the
  repo's. Check: both exit 0.
- [x] 4. Commit the bump, push main, annotated tag v0.2.0, push the tag.
  Check: origin/main has the bump; git ls-remote --tags shows v0.2.0.
- [x] 5. gh release create v0.2.0 with the AppImage asset + a notes file.
  Check: gh release view v0.2.0 shows draft=false + the asset.

## Now
Done: all five steps finished and checked (evidence in PLAN-notes.md).
Release v0.2.0 is published with the AppImage asset. Housekeeping was
inline (the job is a 2-line version bump): version-string grep over the
docs done, no processes left. Archived after the release.

## Running
- none

## Waiting for you
- (none)
# Notes

## Decisions
- Base: e4cc7dc (main == origin/main, clean tree); the housekeeper diffs
  the job against it.
- Version 0.2.0 (user's choice; minor bump — the sampling redesign is a
  visible change). Undo: edit the version line before tagging.
- Release shape follows v0.1.0: annotated tag; asset
  Arena-7-Lighting-<ver>-x86_64.AppImage; notes = intro paragraph +
  "### Download" + "### Quick setup (every mode)", plus a short
  "What changed since v0.1.0" section. gh release create, not draft.
- Build cache is warm (appimage/cache/: appimagetool, python3.12.15
  base, wheels; 285 MB); the previous rebuild was cached/fast. Build
  runs with nice taskset -c 0-7, log /tmp/opencode/appimage-020-build.log.
- Bundle verification: --appimage-extract into /tmp/opencode + diff of
  arena-7-lighting/sampler.py vs the repo copy (byte-identical proves
  the new sampler is in the bundle); plus offscreen --selftest
  (exit 0 + PNG path; propagateSizeHints warning is benign).
- Only tracked file change: the version line in appimage/build-appimage.sh.
  dist/ is gitignored; the AppImage goes to the GitHub release, not git.
- Executor: main runs steps 1-5 directly (one trivial 1-line change +
  command runs; no code writing beyond it). A failed build goes to the
  debugger.
- Tag message convention (from `git for-each-ref v0.1.0`): "Arena 7
  Lighting v0.1.0" -> new tag v0.2.0 gets "Arena 7 Lighting v0.2.0".

## Checks
- Step 1 (2026-12-23, main): build-appimage.sh line 20 version="0.2.0"
  (grep confirms); README.md:83 AppImage filename 0.1.0 -> 0.2.0 (the
  only other 0.1.0 reference in docs; plugin.toml's version is the
  plugin's own, the plugin is unchanged, left alone).
- Step 2 (2026-12-23, main, background shell PID 1271871):
  `nice taskset -c 0-7 bash appimage/build-appimage.sh` exit 0; log tail
  "Built .../dist/Arena-7-Lighting-0.2.0-x86_64.AppImage"; dist file
  139926008 B (same byte size as the 0.1.0 build).
- Step 3 (2026-12-23, main): offscreen --selftest exit 0, PNG 38954 B
  (/tmp/opencode/appimage-020-selftest.png), labels found,
  console_errors []; --appimage-extract to /tmp/opencode/squashfs-root
  exit 0; diff of all 10 bundled items (6 .py, host/, ui_shared/lib/,
  panel.luau, arena_helper.py) vs the repo tree: all identical; bundled
  sampler.py contains ROW_STRIDE (4 hits) — the new sampler is in the
  bundle.
- Step 4 (2026-12-23, main): commit b2288aa "appimage: bump version to
  0.2.0 for release" (build-appimage.sh + README.md, 2 lines) pushed
  (e4cc7dc..b2288aa); annotated tag v0.2.0 "Arena 7 Lighting v0.2.0"
  created + pushed (ls-remote shows the tag ref + ^{}).
- Step 5 (2026-12-23, main): gh release create v0.2.0 with
  dist/Arena-7-Lighting-0.2.0-x86_64.AppImage + notes from
  /tmp/opencode/release-notes-0.2.0.md; gh release view: draft=false,
  published, asset listed,
  https://github.com/0rz0rz0rz/Arena-7-Lighting/releases/tag/v0.2.0.
- Housekeeping (inline, the job is a 2-line bump): version-string grep
  over the docs — README.md:83 fixed, plugin.toml's version intentionally
  left (the plugin is unchanged and not bundled); no processes left
  running (the build shell finished, no probes); no lesson beyond the
  Ideas line.

## Problems
- none yet

## Ideas
- README.md:83 hardcodes the AppImage filename; it goes stale at every
  release — a version-neutral phrasing would end the churn. Not done:
  outside this job's scope.

## Code map
1. appimage/build-appimage.sh: line 20 version="0.1.0" (comment: "No
   __version__ in the project; bump here for each release."); output
   dist/Arena-7-Lighting-$version-$arch.AppImage; bundles
   arena-7-lighting/{main,app_window,instance,ambient,arena_rgb,sampler}.py
   + host/ + ui_shared/ from the plugin dir.
2. Release: gh CLI, repo 0rz0rz0rz/Arena-7-Lighting; v0.1.0 = annotated
   tag on 26bdd1e, asset + notes (intro/Download/Quick setup);
   https://github.com/0rz0rz0rz/Arena-7-Lighting/releases/tag/v0.1.0.