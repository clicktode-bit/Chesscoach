"""Build the standalone app: a single .exe next to this file.

    python build.py             ChessCoach.exe, for your own use (includes chess.com's artwork)
    python build.py --friends   ChessCoach-friends.exe, without chess.com's artwork, for passing on

The tests run first and a failing test stops the build. Close the app before building.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NAME = "ChessCoach"
RUNTIME = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")  # lc0 needs these next to it
REQUIRED = ("engine/stockfish.exe", "engine/lc0/lc0.exe", "engine/lc0/libopenblas.dll", "engine/lc0/COPYING",
            *(f"engine/lc0/{dll}" for dll in RUNTIME), "engine/maia/maia-1100.pb.gz", "engine/maia/maia-1900.pb.gz",
            "engine/maia/LICENSE", "data/puzzles.tsv.gz", "web/index.html", "web/app.js", "web/sound.js", "web/edition.js",
            "web/views/drills.js", "web/views/level.js", "web/views/room.js", "web/pieces/wK.svg", "web/sets/merida/wK.svg",
            "web/sets/CREDITS.txt", "web/voice.js", "base_library.zip")
# chess.com's artwork: in your own build, absent from the one for friends (folders under web/).
CHESSCOM_ART = ("sets/chesscom", "coach", "icons/chesscom", "icons/grades", "sounds")
CHESSCOM_REQUIRED = ("web/sets/chesscom/wK.png", "web/coach/hikaru.png", "web/icons/grades/blunder.png",
                     "web/icons/chesscom/training.svg", "web/sounds/move-self.mp3")


def make_icon(target: Path) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((8, 8, 248, 248), radius=52, fill=(58, 112, 78, 255))
    font = ImageFont.truetype(str(Path(os.environ["WINDIR"]) / "Fonts" / "seguisym.ttf"), 190)
    draw.text((128, 128), "♞", font=font, fill=(255, 255, 255, 255), anchor="mm")
    target.parent.mkdir(parents=True, exist_ok=True)
    image.save(target, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return target


def run_tests() -> None:
    print("Running the tests first…")
    done = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-q"], cwd=ROOT)
    if done.returncode != 0:
        sys.exit("The tests failed, so nothing was built. Fix them, or pass --skip-tests to build anyway.")
    if shutil.which("node"):  # the interface tests need Node; without it they are left out
        if subprocess.run(["node", "--test", "webtests"], cwd=ROOT).returncode != 0:
            sys.exit("The interface tests failed, so nothing was built. Fix them, or pass --skip-tests to build anyway.")
    else:
        print("Node is not installed, so the interface tests were left out.")


def friends_web(target: Path) -> Path:
    """A copy of web/ without chess.com's artwork, set to say so."""
    shutil.rmtree(target, ignore_errors=True)
    source = ROOT / "web"
    skip = {(source / folder).resolve() for folder in CHESSCOM_ART}

    def ignore(folder: str, names: list[str]) -> list[str]:
        return [n for n in names if (Path(folder) / n).resolve() in skip]

    shutil.copytree(source, target, ignore=ignore)
    edition = target / "edition.js"
    text = edition.read_text(encoding="utf-8")
    if "CHESSCOM_ART = true;" not in text:
        sys.exit("web/edition.js no longer says 'CHESSCOM_ART = true;', so the friends copy cannot be switched.")
    edition.write_text(text.replace("CHESSCOM_ART = true;", "CHESSCOM_ART = false;"), encoding="utf-8")
    credits = target / "sets" / "CREDITS.txt"
    kept = [line for line in credits.read_text(encoding="utf-8").splitlines() if "chess.com" not in line.lower()]
    credits.write_text("\n".join(kept) + "\n", encoding="utf-8")
    return target


def publish(built: Path, target: Path, friends: bool) -> None:
    """Check what is inside before replacing the existing app, so a bad build never does."""
    from PyInstaller.archive.readers import CArchiveReader

    inside = {name.replace("\\", "/") for name in CArchiveReader(str(built)).toc}
    wanted = REQUIRED if friends else (*REQUIRED, *CHESSCOM_REQUIRED)
    missing = [name for name in wanted if name not in inside]
    if missing:
        sys.exit(f"The build is incomplete, so the existing app was left alone. Missing: {', '.join(missing)}")
    if friends:
        leaked = sorted(name for name in inside if any(name.startswith(f"web/{folder}/") for folder in CHESSCOM_ART))
        if leaked:
            sys.exit(f"The build for friends still contains chess.com's artwork, so it was not published: {', '.join(leaked[:5])}")
    try:
        os.replace(built, target)
    except OSError:
        sys.exit(f"Close Chess Coach first, then build again. The new copy is {built}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Build Chess Coach as a single .exe")
    parser.add_argument("--friends", action="store_true", help="leave out chess.com's artwork, so it can be passed on")
    parser.add_argument("--skip-tests", action="store_true", help="build without running the tests first")
    args = parser.parse_args()

    engine = ROOT / "engine" / "stockfish.exe"
    if not engine.is_file():
        sys.exit("engine\\stockfish.exe is missing. Download Stockfish from stockfishchess.org first.")
    lc0, networks = ROOT / "engine" / "lc0", ROOT / "engine" / "maia"
    if not (lc0 / "lc0.exe").is_file() or not list(networks.glob("maia-*.pb.gz")):
        sys.exit("engine\\lc0 and engine\\maia are missing. See README.md for where they come from.")
    if not args.skip_tests:
        run_tests()

    import PyInstaller.__main__
    from coach import __version__

    kind = "-friends" if args.friends else ""
    system = Path(os.environ["WINDIR"]) / "System32"
    runtime = [arg for dll in RUNTIME for arg in ("--add-binary", f"{system / dll}{os.pathsep}engine/lc0")]
    spare = [arg for exe in sorted((ROOT / "engine").glob("stockfish-*.exe")) for arg in ("--add-data", f"{exe}{os.pathsep}engine")]
    web = friends_web(ROOT / "build" / "web_friends") if args.friends else ROOT / "web"
    icon = make_icon(ROOT / "build" / "icon.ico")
    staging = ROOT / "build" / f"dist{kind}"
    shutil.rmtree(staging, ignore_errors=True)
    PyInstaller.__main__.run([
        str(ROOT / "run.py"),
        "--name", NAME,
        "--onefile",
        "--windowed",
        "--noconfirm",
        "--distpath", str(staging),
        "--workpath", str(ROOT / "build" / f"work{kind}"),
        "--specpath", str(ROOT / "build"),
        "--icon", str(icon),
        "--add-data", f"{web}{os.pathsep}web",
        "--add-data", f"{engine}{os.pathsep}engine",
        *spare,  # other Stockfish builds (for example one for older processors) are packed too
        "--add-data", f"{lc0}{os.pathsep}engine/lc0",
        "--add-data", f"{networks}{os.pathsep}engine/maia",
        "--add-data", f"{ROOT / 'data' / 'puzzles.tsv.gz'}{os.pathsep}data",
        *runtime,
        "--exclude-module", "tkinter",
        "--exclude-module", "PIL",
    ])
    target = ROOT / f"{NAME}{kind}.exe"
    publish(staging / f"{NAME}.exe", target, args.friends)
    print(f"\nBuilt {target} (version {__version__}, {target.stat().st_size / 1048576:.0f} MB)")


if __name__ == "__main__":
    main()
