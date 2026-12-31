#!/usr/bin/env python3
"""Write appimage/licenses/qt-third-party.txt: the notices of the third-party code inside Qt and Chromium.

The PySide6 wheels do not contain them, so they come from Qt's documentation. Run this after every PySide6
update (needs network access):  python3 appimage/update-qt-notices.py
"""
import concurrent.futures
import html
import re
import sys
import urllib.request
from pathlib import Path

DOCS = "https://doc.qt.io/qt-6/"
INDEXES = ("qtwebengine-licensing.html", "licenses-used-in-qt.html")
# The Qt modules the AppImage ships. qtwaylandcompositor lists the protocols the Wayland client uses too.
MODULES = {"qt", "qtcore", "qtdbus", "qtgui", "qtimageformats", "qtnetwork", "qtpositioning", "qtqml", "qtquick",
           "qtwaylandcompositor", "qtwebengine"}
# Pages Qt links to but does not serve (2026-12-31): the text comes from the project itself.
GITHUB = "https://raw.githubusercontent.com/"
UPSTREAM = {
    "qtwebengine-3rdparty-dav1d-is-an-av1-decoder.html": ("dav1d", GITHUB + "videolan/dav1d/master/COPYING"),
    "qtwebengine-3rdparty-libavif-library-for-encoding-and-decoding-avif-files.html":
        ("libavif", GITHUB + "AOMediaCodec/libavif/main/LICENSE"),
    "qtwebengine-3rdparty-libpng.html": ("libpng", GITHUB + "pnggroup/libpng/libpng16/LICENSE"),
    "qtwebengine-3rdparty-nvidia-control-x-extension-library.html":
        ("NVIDIA Control X Extension Library", GITHUB + "NVIDIA/nvidia-settings/main/src/libXNVCtrl/NVCtrl.c"),
    "qtwebengine-3rdparty-re2-an-efficient-principled-regular-expression-library.html":
        ("RE2", GITHUB + "google/re2/main/LICENSE"),
}


def get(url):
    with urllib.request.urlopen(url, timeout=30) as response:
        return response.read().decode("utf-8")


def plain(fragment):
    # Qt escapes the license texts twice.
    return html.unescape(html.unescape(re.sub(r"<[^>]+>", "", fragment)))


def notice(page):
    """(title, notice) of one page."""
    if page in UPSTREAM:
        title, url = UPSTREAM[page]
        text = get(url)
        if url.endswith(".c"):  # only the license comment at the top
            text = re.sub(r"(?m)^ \* ?", "", text[text.index("/*") + 2:text.index("*/")])
        return title, text.strip()
    source = get(DOCS + page)
    title = plain(re.search(r'(?s)<h1 class="title">(.*?)</h1>', source)[1]).strip()
    body = re.search(r'(?s)<div class="descr" id="details">(.*?)<!-- @@@', source)[1]
    body = re.sub(r"(?s)<h2.*?</h2>", "", body)
    body = re.sub(r"</p>|</div>|<br ?/?>", "\n", body)
    text = re.sub(r"\n{3,}", "\n\n", plain(body)).strip()
    if "<pre" not in source or len(text) < 100:
        raise ValueError("no license text found on " + page)
    return title, text


def main():
    pages = set()
    for index in INDEXES:
        for link in re.findall(r'href="([^"#]*-(?:attribution|3rdparty)-[^"#]*)"', get(DOCS + index)):
            page = link.rsplit("/", 1)[-1]
            if re.split("-(?:attribution|3rdparty)-", page)[0] in MODULES:
                pages.add(page)
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        notices = list(pool.map(notice, sorted(pages)))
    by_text = {}  # many projects share one text, for example Apache-2.0
    for title, text in notices:
        by_text.setdefault(text, set()).add(title)
    out = ["Third-party code inside Qt and Qt WebEngine (Chromium), with its licenses.",
           "Written by appimage/update-qt-notices.py from " + DOCS + INDEXES[1]]
    for titles, text in sorted((sorted(titles, key=str.lower), text) for text, titles in by_text.items()):
        out.append("=" * 100 + "\n" + "\n".join(titles) + "\n" + "=" * 100 + "\n\n" + text)
    target = Path(__file__).resolve().parent / "licenses" / "qt-third-party.txt"
    target.write_text("\n\n".join(out) + "\n", encoding="utf-8")
    print("%d notices, %d different texts: %s" % (len(notices), len(by_text), target))


if __name__ == "__main__":
    sys.exit(main())
