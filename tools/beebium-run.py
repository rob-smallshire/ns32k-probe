"""Run a program in Beebium, as a BBC Master 128 with the Acorn 32016 Co-Processor, and show its screen.

Use the Python environment of Beebium's client, which is where the `beebium` package lives:

    ~/Code/beebium/clients/beebium-python-client/.venv/bin/python tools/beebium-run.py DISC CONF1 [FILE ...]

DISC is an .ssd image. A copy is used, so the original doesn't change. After the program has finished, each FILE
that it wrote to the disc is copied to the directory of --output. BEEBIUM_SERVER names the server to run.
"""
import argparse
import os
import shutil
import tempfile
from pathlib import Path

from beebium.client import Beebium

SERVER = os.environ.get("BEEBIUM_SERVER", str(Path.home() / "Code/beebium/build/src/server/beebium-server"))


def read_dfs_file(disc: bytes, name: str) -> bytes:
    for at in range(8, 8 + disc[0x105], 8):
        if disc[at:at + 7].decode("latin-1").rstrip() == name:
            entry = disc[0x100 + at:0x108 + at]
            length = entry[4] | entry[5] << 8 | (entry[6] >> 4 & 3) << 16
            start = (entry[7] | (entry[6] & 3) << 8) * 256
            return disc[start:start + length]
    raise SystemExit(f"no file {name} on the disc")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("disc_filepath", type=Path)
    parser.add_argument("command")
    parser.add_argument("names", nargs="*", metavar="FILE")
    parser.add_argument("--output", dest="output_dirpath", type=Path, default=Path("."))
    parser.add_argument("--seconds", type=float, default=1200, help="emulated seconds to allow")
    parser.add_argument("--quiet-seconds", type=float, default=60,
                        help="emulated seconds without a change on the screen that mean it has hung")
    parser.add_argument("--raw", action="store_true", help="copy each FILE as it is: otherwise CR becomes LF")
    parser.add_argument("--png", dest="png_filepath", type=Path)
    arguments = parser.parse_args()
    with tempfile.TemporaryDirectory() as work_dirpath:
        disc_filepath = Path(work_dirpath) / "disc.ssd"
        shutil.copy(arguments.disc_filepath, disc_filepath)
        disc_filepath.chmod(0o644)
        with Beebium.launch(server=SERVER, variant="master-128", startup_timeout=20.0,
                            extra_env={"BEEBIUM_NO_PACING": "1"},
                            extra_args=["--floppy", f"0:{disc_filepath}", "--tube-32016"]) as bbc:
            def wait(seconds):
                bbc.run_until_or_timeout(lambda: False, emulated_seconds=seconds)

            def screen():
                text = bbc.video.screen_text().text.replace("_", " ")       # the flashing cursor
                return "\n".join(line.rstrip() for line in text.splitlines() if line.strip())
            wait(5)
            bbc.keyboard.type("*DISC\n")
            wait(2)
            bbc.keyboard.type(arguments.command + "\n")
            last, quiet, used = "", 0.0, 0.0
            while used < arguments.seconds and quiet < arguments.quiet_seconds:
                wait(2)
                used += 2
                now = screen()
                quiet = quiet + 2 if now == last else 0.0
                last = now
                if used > 4 and now.endswith("\n*"):          # back at Pandora's prompt
                    break
            print(last)
            print(f"--- after {used - quiet:.0f} emulated seconds")
            if arguments.png_filepath:
                bbc.video.capture_frame().save_png(arguments.png_filepath)
        disc = disc_filepath.read_bytes()
    for name in arguments.names:
        (arguments.output_dirpath / name).write_bytes(
            read_dfs_file(disc, name) if arguments.raw else read_dfs_file(disc, name).replace(b"\r", b"\n"))


if __name__ == "__main__":
    main()
