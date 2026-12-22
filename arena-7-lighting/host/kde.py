# Vendored from Umbriel-Settings (MIT), adapted for Arena 7 Lighting.
"""Read KDE color schemes (.colors files), such as the one selected in qt6ct."""

import configparser
import os


def xdg_config_home():
    return os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")


def qt6ct_config_path():
    return os.path.join(xdg_config_home(), "qt6ct", "qt6ct.conf")


def parse_rgb(value):
    """(r, g, b) from a KDE color value "r,g,b" (an alpha part is ignored), or None when it isn't one."""
    parts = value.split(",")
    if len(parts) < 3:
        return None
    try:
        rgb = tuple(int(part.strip()) for part in parts[:3])
    except ValueError:
        return None
    return rgb if all(0 <= component <= 255 for component in rgb) else None


def _read_ini(path):
    """A case-keeping, non-interpolating parser over `path`; raises OSError, UnicodeError, configparser.Error."""
    parser = configparser.RawConfigParser(strict=False, interpolation=None)
    parser.optionxform = str
    with open(path, encoding="utf-8") as handle:
        parser.read_file(handle)
    return parser


def read_scheme(path):
    """{(section, key): (r, g, b)} for every valid color in a KDE .colors file; {} when it can't be read."""
    try:
        parser = _read_ini(path)
    except (OSError, UnicodeError, configparser.Error):
        return {}
    colors = {}
    for section in parser.sections():
        for key, value in parser.items(section):
            rgb = parse_rgb(value)
            if rgb is not None:
                colors[(section, key)] = rgb
    return colors


def qt6ct_scheme_path(config_path=None, require_custom=True):
    """Return the KDE color scheme qt6ct uses; raise ValueError when there is none.

    With `require_custom`, a scheme only counts while qt6ct's custom palette is switched on (what qt6ct applies).
    """
    config_path = config_path or qt6ct_config_path()
    if not os.path.isfile(config_path):
        raise ValueError("qt6ct configuration not found")
    try:
        parser = _read_ini(config_path)
    except (OSError, UnicodeError, configparser.Error) as error:
        raise ValueError(f"qt6ct configuration is not readable: {error}") from error
    custom = parser.get("Appearance", "custom_palette", fallback="false").strip().lower() == "true"
    if require_custom and not custom:
        raise ValueError("qt6ct custom palette is not enabled")
    scheme = parser.get("Appearance", "color_scheme_path", fallback="").strip().strip('"')
    if not scheme:
        raise ValueError("No qt6ct color scheme is selected")
    scheme = os.path.expanduser(scheme)
    if not os.path.isabs(scheme):
        scheme = os.path.join(os.path.dirname(config_path), scheme)
    return scheme