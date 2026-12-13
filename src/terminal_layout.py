"""日本語の幅を考慮したターミナル描画。"""

import curses
import os
import unicodedata


PALETTES = {
    "dark": (
        curses.COLOR_CYAN,
        curses.COLOR_GREEN,
        curses.COLOR_RED,
        curses.COLOR_YELLOW,
    ),
    # 白・明背景で黄やシアンが沈まない高コントラスト配色。
    "light": (
        curses.COLOR_BLUE,
        curses.COLOR_GREEN,
        curses.COLOR_RED,
        curses.COLOR_MAGENTA,
    ),
}

# 256色端末用。操作・完了・エラー・警告の文字色、罫線、案内の文字色と背景色。
_EXTENDED_PALETTES = {
    "dark": ((147, 115, 211, 222), 103, 189, 236),
    "light": ((61, 22, 125, 94), 60, 60, 255),
}

# ロゴと同じ順に並べた操作色、罫線色、案内の背景色。
_LOGO_MOTION_PALETTES = {
    "dark": (
        (39, 74, 117), (69, 68, 111), (141, 104, 147),
        (183, 140, 183), (176, 139, 218), (204, 168, 211),
    ),
    "light": (
        (24, 31, 195), (25, 67, 153), (61, 104, 189),
        (98, 139, 189), (126, 132, 225), (161, 168, 224),
    ),
}

_RAINBOW_MOTION_PALETTES = {
    "dark": (
        (116, 73, 23), (117, 67, 24), (111, 68, 17), (147, 103, 17),
        (177, 133, 53), (212, 169, 53), (211, 132, 52), (216, 137, 52),
        (221, 143, 58), (185, 142, 58), (156, 107, 22), (115, 72, 22),
    ),
    "light": (
        (24, 30, 195), (25, 31, 195), (25, 67, 189), (61, 103, 189),
        (91, 97, 225), (125, 132, 225), (161, 168, 224), (124, 131, 224),
        (130, 137, 230), (94, 101, 230), (28, 64, 194), (29, 66, 194),
    ),
}

STATUS_PREFIXES = {
    "error": "[エラー] ",
    "warning": "[注意] ",
    "update": "[更新] ",
    "success": "[完了] ",
}

_LOGO_ROWS = (
    "        ▄██",
    "██▄   ▄██▀",
    "  ▀████▀",
)
_LOGO_SCALE = 2
_UI_LOGO_ROWS = tuple(
    "".join(pixel * _LOGO_SCALE for pixel in row.translate(half)).rstrip()
    for row in _LOGO_ROWS
    for half in (str.maketrans("▄▀", " █"), str.maketrans("▄▀", "█ "))
)
UI_LOGO_WIDTH = max(map(len, _UI_LOGO_ROWS))
_LOGO_COLORS = (39, 69, 99, 141, 176, 204)
_LOGO_PAIR_START = 5
_BORDER_PAIR = _LOGO_PAIR_START + len(_LOGO_COLORS)
_STATUS_PAIR_START = _BORDER_PAIR + 1
_RAINBOW_HUES = len(_RAINBOW_MOTION_PALETTES["dark"])
_MOTION_BAND_WIDTH = 5
_LOGO_MOTION_PERIOD = 2 * (len(_LOGO_COLORS) - 1)
_MOTION_ACCENT_START = _STATUS_PAIR_START + 4
_MOTION_BORDER_START = _MOTION_ACCENT_START + _RAINBOW_HUES
_MOTION_SURFACE_START = _MOTION_BORDER_START + _RAINBOW_HUES
_MOTION_PAIRS = {1: _MOTION_ACCENT_START, _BORDER_PAIR: _MOTION_BORDER_START, _STATUS_PAIR_START: _MOTION_SURFACE_START}


def no_color_enabled(environ=None):
    """NO_COLOR 環境変数が有効（空でない値）か返す。"""
    env = os.environ if environ is None else environ
    return bool(env.get("NO_COLOR"))


def print_logo(stream):
    """出席のチェックマークを対話端末に表示する。"""
    rows = _LOGO_ROWS
    try:
        "".join(rows).encode(stream.encoding or "utf-8")
    except UnicodeEncodeError:
        rows = tuple(row.translate(str.maketrans("▄█▀", "###")) for row in rows)
    if not no_color_enabled() and os.environ.get("TERM") != "dumb":
        rows = tuple(
            "".join(
                f"\x1b[38;5;{_LOGO_COLORS[column // 2]}m{pixel}\x1b[0m" if pixel != " " else " "
                for column, pixel in enumerate(row)
            )
            for row in rows
        )
    print(*rows, sep="\n", file=stream, flush=True)


def _is_light_color_index(index):
    if index < 0:
        return False
    if index < 16:
        # 8 は bright black（暗灰色）のため暗背景として扱う。
        return index == 7 or index >= 9
    if index <= 231:
        offset = index - 16
        red, green, blue = offset // 36, (offset // 6) % 6, offset % 6
        return (0.2126 * red + 0.7152 * green + 0.0722 * blue) >= 3.0
    if index <= 255:
        return index >= 244
    return False


def detect_theme(environ=None):
    """ATTENDANCE_UI_THEME と COLORFGBG からテーマ（light / dark）を決める。"""
    env = os.environ if environ is None else environ
    setting = (env.get("ATTENDANCE_UI_THEME") or "").strip().lower()
    if setting in ("light", "dark"):
        return setting
    colorfgbg = (env.get("COLORFGBG") or "").strip()
    if colorfgbg:
        last = colorfgbg.split(";")[-1].strip()
        if last.isascii() and last.isdecimal():
            return "light" if _is_light_color_index(int(last)) else "dark"
    return "dark"


def init_colors(environ=None, *, mode="logo"):
    """NO_COLOR と背景色に応じてカラーペアを初期化し、色使用可否を返す。"""
    if no_color_enabled(environ):
        return False
    try:
        if not curses.has_colors():
            return False
        curses.start_color()
        theme = detect_theme(environ)
        background = -1
        try:
            curses.use_default_colors()
        except curses.error:
            background = curses.COLOR_WHITE if theme == "light" else curses.COLOR_BLACK
        extended = _supports_extended_colors()
        if extended:
            for number, foreground in enumerate(_LOGO_COLORS, _LOGO_PAIR_START):
                curses.init_pair(number, foreground, background)
        if extended and mode != "solid":
            foregrounds, border, info, surface = _EXTENDED_PALETTES[theme]
            for number, foreground in enumerate((info, *foregrounds[1:]), _STATUS_PAIR_START):
                curses.init_pair(number, foreground, surface)
            curses.init_pair(_BORDER_PAIR, border, background)
            if color_gradient_enabled(environ, mode=mode):
                palette = _RAINBOW_MOTION_PALETTES[theme] if mode == "rainbow" else _LOGO_MOTION_PALETTES[theme]
                panel_text = 189 if mode == "rainbow" and theme == "dark" else 237
                for index, (accent, edge, panel) in enumerate(palette):
                    curses.init_pair(_MOTION_ACCENT_START + index, accent, background)
                    curses.init_pair(_MOTION_BORDER_START + index, edge, background)
                    curses.init_pair(_MOTION_SURFACE_START + index, panel_text, panel)
        else:
            foregrounds = PALETTES[theme]
        for number, foreground in enumerate(foregrounds, 1):
            curses.init_pair(number, foreground, background)
        return True
    except curses.error:
        return False


def _supports_extended_colors():
    return (getattr(curses, "COLORS", 0) >= 256
            and getattr(curses, "COLOR_PAIRS", 0) >= _STATUS_PAIR_START + 4)


def color_gradient_enabled(environ=None, *, mode="logo"):
    hues = _RAINBOW_HUES if mode == "rainbow" else len(_LOGO_COLORS)
    return (mode != "solid" and _supports_extended_colors() and not no_color_enabled(environ)
            and getattr(curses, "COLOR_PAIRS", 0) >= _MOTION_SURFACE_START + hues)


def prefix_text(kind, text):
    """色だけに依存せず状態を判別できるようテキスト接頭辞を付与する。"""
    prefix = STATUS_PREFIXES.get(kind, "")
    if not prefix or not text or text.startswith(prefix):
        return text
    return f"{prefix}{text}"


def text_width(text):
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def fit_text(text: str, width: int) -> str:
    result, used = [], 0
    for char in text.replace("\n", " "):
        if unicodedata.category(char).startswith("C"):
            continue
        size = text_width(char)
        if used + size > width:
            break
        result.append(char)
        used += size
    return "".join(result)


def wrap_text(text, width):
    lines = []
    for paragraph in text.splitlines() or [""]:
        paragraph = fit_text(paragraph, max(1, text_width(paragraph)))
        while paragraph:
            line = fit_text(paragraph, max(2, width))
            lines.append(line)
            paragraph = paragraph[len(line):]
    return lines or [""]


def color(number):
    if no_color_enabled():
        return 0
    try:
        return curses.color_pair(number)
    except curses.error:
        return 0


class Canvas:
    def __init__(self, screen, *, use_colors=True, color_step=None, color_mode="logo"):
        self.screen = screen
        self.height, self.width = screen.getmaxyx()
        self.use_colors = bool(use_colors) and not no_color_enabled()
        self.color_mode = color_mode
        self.extended_colors = self.use_colors and _supports_extended_colors()
        self.color_step = color_step if self.extended_colors and color_mode != "solid" else None

    def color(self, number):
        if not self.use_colors:
            return 0
        return color(number)

    def status_color(self, tone):
        if self.extended_colors and self.color_mode != "solid":
            return self.color(_STATUS_PAIR_START + tone - 1)
        return self.color(tone) | curses.A_REVERSE

    def _motion_start(self, attr):
        if self.color_step is None:
            return None
        return _MOTION_PAIRS.get(curses.pair_number(attr))

    def _motion_hue(self, position):
        band = (position - self.color_step) // _MOTION_BAND_WIDTH
        if self.color_mode == "rainbow":
            return band % _RAINBOW_HUES
        band %= _LOGO_MOTION_PERIOD
        return min(band, _LOGO_MOTION_PERIOD - band)

    def _motion_attr(self, start, attr, y, x):
        hue = self._motion_hue(x + y * 2)
        return (attr & ~curses.A_COLOR) | self.color(start + hue)

    def put(self, y, x, text, attr=0, width=None):
        if not (0 <= y < self.height - 1 and 0 <= x < self.width - 1):
            return
        limit = self.width - x - 1
        if width is not None:
            limit = min(limit, width)
        text = fit_text(text, limit)
        start = self._motion_start(attr)
        try:
            if start is None or (start != _MOTION_SURFACE_START and not text.strip()):
                self.screen.addstr(y, x, text, attr)
                return
            run_column = x
            run = []
            paint = self._motion_attr(start, attr, y, x)
            for char in text:
                next_paint = paint if unicodedata.combining(char) else self._motion_attr(start, attr, y, x)
                if next_paint != paint:
                    self.screen.addstr(y, run_column, "".join(run), paint)
                    run_column, run, paint = x, [], next_paint
                run.append(char)
                x += text_width(char)
            if run:
                self.screen.addstr(y, run_column, "".join(run), paint)
        except curses.error:
            pass

    def logo(self, y, x):
        pixel_width = _LOGO_SCALE * 2
        for row, pixels in enumerate(_UI_LOGO_ROWS):
            for column, pixel in enumerate(pixels):
                if pixel != " ":
                    pair = 1
                    if self.extended_colors:
                        hue = column // pixel_width
                        if self.color_step is not None:
                            hue = self._motion_hue(column * _MOTION_BAND_WIDTH // pixel_width)
                        rainbow = self.color_mode == "rainbow" and self.color_step is not None
                        pair = (_MOTION_ACCENT_START if rainbow else _LOGO_PAIR_START) + hue
                    self.put(y + row, x + column, pixel, self.color(pair), 1)

    def fill(self, y, x, width, height, attr=0):
        for row in range(y, y + height):
            self.put(row, x, " " * width, attr, width)

    def box(self, y, x, width, height, title="", attr=None):
        title_attr = self.color(1) if attr is None else attr
        if attr is None:
            attr = self.color(_BORDER_PAIR) if self.extended_colors and self.color_mode != "solid" else title_attr
        self.fill(y, x, width, height)
        start = self._motion_start(attr)
        # ACSは端末が持つ罫線を使うため、日本語ロケールでも幅がずれない。
        try:
            for row in (y, y + height - 1):
                if start is None:
                    self.screen.hline(row, x + 1, curses.ACS_HLINE, width - 2, attr)
                else:
                    for col in range(x + 1, x + width - 1):
                        self.screen.addch(row, col, curses.ACS_HLINE, self._motion_attr(start, attr, row, col))
            for col in (x, x + width - 1):
                if start is None:
                    self.screen.vline(y + 1, col, curses.ACS_VLINE, height - 2, attr)
                else:
                    for row in range(y + 1, y + height - 1):
                        self.screen.addch(row, col, curses.ACS_VLINE, self._motion_attr(start, attr, row, col))
            for row, col, glyph in ((y, x, curses.ACS_ULCORNER), (y, x + width - 1, curses.ACS_URCORNER), (y + height - 1, x, curses.ACS_LLCORNER), (y + height - 1, x + width - 1, curses.ACS_LRCORNER)):
                paint = attr if start is None else self._motion_attr(start, attr, row, col)
                self.screen.addch(row, col, glyph, paint)
        except (curses.error, AttributeError):
            self.put(y, x, "+" + "-" * (width - 2) + "+", attr)
            self.put(y + height - 1, x, "+" + "-" * (width - 2) + "+", attr)
            for row in range(y + 1, y + height - 1):
                self.put(row, x, "|", attr)
                self.put(row, x + width - 1, "|", attr)
        if title:
            self.put(y, x + 2, f" {title} ", title_attr | curses.A_BOLD, width - 4)

    def button(self, y, x, label, focused=False, enabled=True):
        attr = self.color(1) | curses.A_BOLD if enabled else curses.A_DIM
        if focused:
            attr |= curses.A_REVERSE
        self.put(y, x, f" {label} ", attr)
