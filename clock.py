"""透明背景的 Catppuccin Mocha 终端时钟。"""

import argparse
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from select import select
from time import sleep

from rich import box
from rich.align import Align
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.text import Text


MAUVE = "#cba6f7"
LAVENDER = "#b4befe"
TEAL = "#94e2d5"
SUBTEXT = "#bac2de"
BORDER = "#6c7086"

GLYPHS = {
    "0": ("111", "101", "101", "101", "111"),
    "1": ("010", "110", "010", "010", "111"),
    "2": ("111", "001", "111", "100", "111"),
    "3": ("111", "001", "111", "001", "111"),
    "4": ("101", "101", "111", "001", "001"),
    "5": ("111", "100", "111", "001", "111"),
    "6": ("111", "100", "111", "101", "111"),
    "7": ("111", "001", "010", "010", "010"),
    "8": ("111", "101", "111", "101", "111"),
    "9": ("111", "101", "111", "001", "111"),
    ":": ("0", "1", "0", "1", "0"),
}


def pixel_time(parts: tuple[tuple[str, str], ...], width: int, height: int, gap: int) -> Text:
    # Distribute leftover columns across the 20 pixels of HH:MM:SS.
    ink_width = width - 7 * gap
    pixel_widths = [(i + 1) * ink_width // 20 - i * ink_width // 20 for i in range(20)]
    rows = []
    for row in range(5):
        line = Text(no_wrap=True)
        column = 0
        for value, color in parts:
            for char in value:
                if line:
                    line.append(" " * gap)
                pixels = GLYPHS[char][row]
                strokes = [
                    ("█" if pixel == "1" else " ") * pixel_widths[column + offset]
                    for offset, pixel in enumerate(pixels)
                ]
                line.append("".join(strokes), style=color)
                column += len(pixels)
        row_height = (row + 1) * height // 5 - row * height // 5
        rows.extend([line] * row_height)
    return Text("\n").join(rows)


def time_width(size: int) -> int:
    # Six 3-pixel digits, two 1-pixel colons and seven gaps.
    return 20 * (size + 1) + 7 * ((size + 1) // 2)


def fitting_size(width: int, height: int) -> int:
    for size in range(min(width // 20, height * 2 // 5), 0, -1):
        if width >= time_width(size) + 8 and height >= 5 * (size + 1) // 2 + 6:
            return size
    return 0


def clock_face(now: datetime, width: int, height: int, size: int | None = 1) -> Align:
    parts = (
        (now.strftime("%H"), MAUVE), (":", BORDER),
        (now.strftime("%M"), LAVENDER), (":", BORDER),
        (now.strftime("%S"), TEAL),
    )
    stamp = Text.assemble(*parts)
    if width < 12 or height < 3:
        if width < 8:
            stamp = stamp[:5]
        stamp.truncate(width)
        return Align.center(stamp, height=height, vertical="middle")

    weekday = "一二三四五六日"[now.weekday()]
    date = Text(f"{now:%Y-%m-%d}  星期{weekday}", style=SUBTEXT)
    if size is None and width >= 31 and height >= 7:
        inner_width = width - 4
        show_date = height >= 8
        digits = pixel_time(parts, inner_width, height - 2 - int(show_date), max(1, inner_width // 47))
        face = Group(digits, Align.center(date)) if show_date else digits
        return Align.center(Panel(face, box=box.ROUNDED, border_style=BORDER, padding=(0, 1)))

    size = min(size or 0, fitting_size(width, height))
    time_display = stamp
    if size:
        pixel_width = size + 1
        time_display = pixel_time(parts, time_width(size), 5 * pixel_width // 2, pixel_width // 2)
    content = [Align.center(time_display)]
    if height >= 5 and width >= date.cell_len + 4:
        if size:
            content.append(Text(""))
        content.append(Align.center(date))

    panel = Panel(
        Group(*content),
        box=box.ROUNDED,
        border_style=BORDER,
        width=min(width, time_width(size) + 12 if size else max(24, date.cell_len + 4)),
        padding=(1, 2) if size else (0, 1),
    )
    return Align.center(panel, height=height, vertical="middle")


@contextmanager
def resize_input() -> Iterator[int | None]:
    if os.name != "posix" or not sys.stdin.isatty():
        yield None
        return

    import termios
    import tty

    fd = sys.stdin.fileno()
    original = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd, termios.TCSANOW)
        yield fd
    finally:
        termios.tcsetattr(fd, termios.TCSANOW, original)


def parse_size(value: str) -> int | None:
    if value == "full":
        return None
    if value.isascii() and value.isdecimal():
        return int(value)
    raise argparse.ArgumentTypeError("请输入非负整数或 full")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--size", type=parse_size, metavar="N|full", default=1,
        help="0 为紧凑数字，1（默认）及以上逐级放大，full 铺满窗口。运行中按 f 铺满，按 +/- 调节",
    )
    size = parser.parse_args().size
    console = Console()
    if not console.is_terminal:
        console.print(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), soft_wrap=True)
        return

    def frame() -> Align:
        width, height = console.size
        return clock_face(datetime.now(), width, height, size)

    try:
        with resize_input() as fd, Live(
            console=console, screen=True, auto_refresh=False, get_renderable=frame
        ) as live:
            live.refresh()
            while True:
                timeout = 1 - datetime.now().microsecond / 1_000_000
                if fd is None:
                    sleep(timeout)
                elif select([fd], [], [], timeout)[0]:
                    keys = os.read(fd, 64)
                    if not keys:
                        break
                    for key in keys:
                        limit = fitting_size(*console.size)
                        if key in b"fF":
                            size = None
                        elif key in b"+=" and size is not None:
                            size = size + 1 if size < limit else None
                        elif key == ord("-"):
                            size = limit if size is None else max(0, min(size, limit) - 1)
                live.refresh()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
