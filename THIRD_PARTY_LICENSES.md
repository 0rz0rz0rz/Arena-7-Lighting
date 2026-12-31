# Third-party software

Arena 7 Lighting itself is MIT licensed, see [LICENSE](LICENSE). This page lists the work of others in it.

## In the source code

| Part | License | Copyright |
| --- | --- | --- |
| [Tabler Icons](https://github.com/tabler/tabler-icons) font, in `arena-7-lighting-app/host/web/fonts/` (in the AppImage: `arena-7-lighting/host/web/fonts/`) | MIT, [text](arena-7-lighting-app/host/web/fonts/LICENSE-tabler-icons.txt) | 2020-2025 Paweł Kuna |
| USB protocol of the speakers, learned from [Prismatic for macOS](https://github.com/szamski/Prismatic-for-macOS) | MIT, the same text as [LICENSE](LICENSE) | 2026 Maciej Szamowski |

The Noctalia plugin contains no other third-party software.

## Only in the AppImage

The license texts are in [appimage/licenses/](appimage/licenses/). Inside the AppImage they are in
`usr/share/licenses/Arena-7-Lighting/`.

| Part | License | Text | Source code |
| --- | --- | --- | --- |
| Qt 6.12.0, with Qt WebEngine | LGPLv3 | [LGPL-3.0.txt](appimage/licenses/LGPL-3.0.txt), [GPL-3.0.txt](appimage/licenses/GPL-3.0.txt) | [Qt 6.12.0](https://download.qt.io/archive/qt/6.12/6.12.0/) |
| PySide6 and Shiboken 6.12.0 | LGPLv3 | the same | [PySide6 6.12.0](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.0-src/) |
| Third-party code inside Qt, including Chromium and ICU | various, the strictest is LGPL 2.1 | [qt-third-party.txt](appimage/licenses/qt-third-party.txt), [LGPL-2.1.txt](appimage/licenses/LGPL-2.1.txt) | part of the Qt source |
| Python 3.12.15 | PSF | [python.txt](appimage/licenses/python.txt) | [python.org](https://www.python.org/downloads/source/) |
| Lupa 2.8, with Lua and LuaJIT | MIT | next to the package, in `lupa-2.8.dist-info/licenses/`, and [luajit.txt](appimage/licenses/luajit.txt) | [lupa](https://github.com/scoder/lupa) |
| packaging 26.3 | Apache 2.0 or BSD | next to the package, in `packaging-26.3.dist-info/licenses/` | [packaging](https://github.com/pypa/packaging) |
| OpenSSL 3.5.9 | Apache 2.0 | [Apache-2.0.txt](appimage/licenses/Apache-2.0.txt) | [openssl](https://github.com/openssl/openssl) |
| libffi 3.0.13 | MIT | [libffi.txt](appimage/licenses/libffi.txt) | [libffi](https://github.com/libffi/libffi) |
| bzip2 1.0.6 | bzip2 | [bzip2.txt](appimage/licenses/bzip2.txt) | [bzip2](https://sourceware.org/bzip2/) |
| liblzma 5.2.2 | public domain | [xz.txt](appimage/licenses/xz.txt) | [xz](https://github.com/tukaani-project/xz) |
| SQLite 3.53.4 | public domain | none needed | [sqlite.org](https://www.sqlite.org/) |
| Start scripts of python-appimage | MIT | [python-appimage.txt](appimage/licenses/python-appimage.txt) | [python-appimage](https://github.com/niess/python-appimage/tree/master/python_appimage/data) |
| AppImage runtime 20251108, with libfuse 3.15.0 (LGPL 2.1), musl, squashfuse, zstd and zlib | MIT and others | [appimage-runtime.txt](appimage/licenses/appimage-runtime.txt), [LGPL-2.1.txt](appimage/licenses/LGPL-2.1.txt) | [type2-runtime](https://github.com/AppImage/type2-runtime/tree/20251108), [libfuse](https://github.com/libfuse/libfuse/releases/tag/fuse-3.15.0) |

## Using your own Qt

Qt and PySide6 are unmodified and are separate library files, so you can replace them with your own build:

1. Run the AppImage with `--appimage-extract`. This creates the folder `squashfs-root`.
2. Replace the files in `squashfs-root/opt/python3.12/lib/python3.12/site-packages/PySide6/`.
3. Start `squashfs-root/AppRun`.
