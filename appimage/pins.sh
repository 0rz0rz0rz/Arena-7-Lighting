# Pinned downloads for the Arena 7 Lighting AppImage build.
# Base image and appimagetool pins are reused verbatim from Umbriel-Settings'
# appimage/pins.sh (read-only reference). Wheel pins (PySide6-Essentials +
# shiboken6, with sha256) live in requirements.lock.
PINNED_PYTHON_VERSION="3.12"
BASE_IMAGE_URL_x86_64="https://github.com/niess/python-appimage/releases/download/python3.12/python3.12.15-cp312-cp312-manylinux2014_x86_64.AppImage"
BASE_IMAGE_SHA256_x86_64="a6a9bf619a3e21c5623be144d8ac4e458e1a5b5c133b1cc99b142d6e71b82c76"
APPIMAGETOOL_URL_x86_64="https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage"
APPIMAGETOOL_SHA256_x86_64="ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0"
BASE_IMAGE_URL_aarch64="https://github.com/niess/python-appimage/releases/download/python3.12/python3.12.15-cp312-cp312-manylinux2014_aarch64.AppImage"
BASE_IMAGE_SHA256_aarch64="d840bd3a10adf0f6915786fda714662fcf407defb72c06e4cfe7686b9839808f"
APPIMAGETOOL_URL_aarch64="https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-aarch64.AppImage"
APPIMAGETOOL_SHA256_aarch64="f0837e7448a0c1e4e650a93bb3e85802546e60654ef287576f46c71c126a9158"
