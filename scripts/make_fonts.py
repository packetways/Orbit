r"""Download the app's two fonts from Google Fonts into frontend/vendor/fonts/ and write fonts.css.

    .\.venv\Scripts\python.exe scripts\make_fonts.py

Gothic A1 (Korean text) and Space Grotesk (numbers and short Latin labels) are the fonts of the Figma drafts.
The full Gothic A1 files are 2.3 MB per weight, so this asks Google's own subsetter (css2 with `text=`) for
only the characters the screen can show:

  core     every syllable written in the app (frontend/app and the mock server's messages) plus ASCII.
           A page normally loads only this file per weight (about 25 KB).
  1 .. 4   the 2,350 common Hangul syllables of KS X 1001, minus the core, cut into four pieces because Google
           accepts at most about 600 characters per request. The browser fetches a piece only when a page
           shows a syllable that is not in the core (a Korean photo file name, a new server message).

fonts.css lists the pieces before the core: for faces with the same name and weight the browser tries the
last one first, so core wins for its own characters. Run this again after adding a weight. Re-running after
changing screen text is optional: new syllables are already in pieces 1 .. 4.

Both fonts are under the SIL Open Font License 1.1. Their OFL.txt files from github.com/google/fonts are saved
next to the fonts.
"""
import pathlib
import re
import sys
import urllib.parse
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "frontend" / "vendor" / "fonts"
SOURCES = [ROOT / "frontend" / "app", ROOT / "frontend" / "mock" / "server.py"]

GOTHIC_WEIGHTS = [400, 700, 800, 900]     # body, bold labels, buttons, headings (app.css)
GROTESK_WEIGHTS = [500, 700]
PIECE = 590                               # characters per Google request; 600 works, 900 does not

# Google sends woff2 only to a browser it knows; without this it answers with TTF.
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
OFL = {
    "gothic-a1": "https://raw.githubusercontent.com/google/fonts/main/ofl/gothica1/OFL.txt",
    "space-grotesk": "https://raw.githubusercontent.com/google/fonts/main/ofl/spacegrotesk/OFL.txt",
}
HANGUL = re.compile("[가-힣]")
SYMBOLS = "×·→←↑↓…–—‘’“”•°~"


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def ks_x_1001():
    """The 2,350 syllables of KS X 1001 in Unicode order (EUC-KR rows 0xB0..0xC8)."""
    out = []
    for hi in range(0xB0, 0xC9):
        for lo in range(0xA1, 0xFF):
            try:
                out.append(bytes([hi, lo]).decode("euc-kr"))
            except UnicodeDecodeError:
                pass
    return out


def app_text():
    chars = set()
    for source in SOURCES:
        files = source.rglob("*") if source.is_dir() else [source]
        for path in files:
            if path.is_file() and path.suffix in (".js", ".html", ".css", ".py"):
                chars |= set(HANGUL.findall(path.read_text(encoding="utf-8")))
    return chars


def ranges(codes):
    """[0x41, 0x42, 0x43, 0x50] -> 'U+41-43, U+50'."""
    codes = sorted(set(codes))
    parts, start = [], codes[0]
    for prev, cur in zip(codes, codes[1:] + [None]):
        if cur != prev + 1:
            parts.append(f"U+{start:X}" if start == prev else f"U+{start:X}-{prev:X}")
            start = cur
    return ", ".join(parts)


def subset(family, weight, text, name):
    query = urllib.parse.urlencode({"family": f"{family}:wght@{weight}", "text": text})
    css = fetch(f"https://fonts.googleapis.com/css2?{query}").decode()
    urls = re.findall(r"url\((https://fonts\.gstatic\.com/[^)]+)\) format\('woff2'\)", css)
    if len(urls) != 1:
        sys.exit(f"{family} {weight} {name}: expected one woff2 file from Google, got {len(urls)}")
    data = fetch(urls[0])
    if data[:4] != b"wOF2":
        sys.exit(f"{family} {weight} {name}: not a woff2 file")
    (OUT / name).write_bytes(data)
    return len(data)


def face(family, weight, name, unicode_range):
    return (f"@font-face {{\n  font-family: \"{family}\";\n  font-style: normal;\n  font-weight: {weight};\n"
            f"  font-display: swap;\n  src: url(\"{name}\") format(\"woff2\");\n  unicode-range: {unicode_range};\n}}\n")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.woff2"):          # the piece count can change between runs
        old.unlink()
    latin = "".join(chr(c) for c in range(0x20, 0x7F)) + SYMBOLS
    core = sorted(app_text())
    rest = [c for c in ks_x_1001() if c not in set(core)]
    pieces = [rest[i:i + PIECE] for i in range(0, len(rest), PIECE)]

    # Each piece covers a run of the Hangul block with no gaps, from U+AC00 to U+D7A3.
    bounds = [0xAC00] + [ord(p[0]) for p in pieces[1:]] + [0xD7A4]
    piece_ranges = [f"U+{a:X}-{b - 1:X}" for a, b in zip(bounds, bounds[1:])]
    core_range = ranges([ord(c) for c in latin + "".join(core)])

    css = [f"/* Made by scripts/make_fonts.py from Google Fonts. Gothic A1 and Space Grotesk, SIL OFL 1.1\n"
           f"   (OFL-gothic-a1.txt, OFL-space-grotesk.txt). Core: {len(core)} syllables written in the app plus\n"
           f"   ASCII. Pieces 1-{len(pieces)}: the other {len(rest)} common syllables of KS X 1001. */\n"]
    total = 0
    for weight in GOTHIC_WEIGHTS:
        for i, (piece, piece_range) in enumerate(zip(pieces, piece_ranges), 1):
            name = f"gothic-a1-{weight}-{i}.woff2"
            total += subset("Gothic A1", weight, "".join(piece), name)
            css.append(face("Gothic A1", weight, name, piece_range))
        name = f"gothic-a1-{weight}-core.woff2"
        total += subset("Gothic A1", weight, latin + "".join(core), name)
        css.append(face("Gothic A1", weight, name, core_range))
    for weight in GROTESK_WEIGHTS:
        name = f"space-grotesk-{weight}.woff2"
        total += subset("Space Grotesk", weight, latin, name)
        css.append(face("Space Grotesk", weight, name, ranges([ord(c) for c in latin])))
    (OUT / "fonts.css").write_text("\n".join(css), encoding="utf-8", newline="\n")

    for family, url in OFL.items():
        text = fetch(url)
        if b"SIL OPEN FONT LICENSE" not in text.upper():
            sys.exit(f"{family}: OFL.txt does not look like the license")
        (OUT / f"OFL-{family}.txt").write_bytes(text)

    print(f"core {len(core)} syllables, {len(pieces)} pieces of {[len(p) for p in pieces]}, "
          f"{len(GOTHIC_WEIGHTS) * (len(pieces) + 1) + len(GROTESK_WEIGHTS)} files, {total / 1024:.0f} KB")


if __name__ == "__main__":
    main()
