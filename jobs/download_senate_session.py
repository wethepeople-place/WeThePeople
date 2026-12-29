"""Download a complete Senate XML session using one UTC time snapshot."""
import argparse
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils.congress_term import term

BASE = "https://www.senate.gov/legislative/LIS"


def download(url, dest):
    subprocess.run([
        "curl", "--fail", "--silent", "--show-error", "--location",
        "--retry", "5", "--retry-all-errors", "--connect-timeout", "20", "--max-time", "60",
        "--user-agent", "PoliticsGram/1.0 (civic transparency; https://politicsgram.com)",
        url, "-o", str(dest),
    ], check=True)


def fetch(folder, *, probe=False, moment=None):
    congress, session = term(moment)
    folder.mkdir(parents=True, exist_ok=True)
    menu = folder / "menu.htm"
    download(f"{BASE}/roll_call_lists/vote_menu_{congress}_{session}.htm", menu)
    pattern = rf"vote_{congress}_{session}_([0-9]{{5}})\.htm"
    rolls = sorted({int(n) for n in re.findall(pattern, menu.read_text(errors="replace"))})
    if not rolls or len(rolls) > 1000 or rolls != list(range(1, len(rolls) + 1)):
        raise ValueError(f"Missing or incomplete Senate roll-call menu for {congress}/{session}")
    for roll in (rolls[-1:] if probe else rolls):
        name = f"vote_{congress}_{session}_{roll:05d}.xml"
        download(f"{BASE}/roll_call_votes/vote{congress}{session}/{name}", folder / name)
        if not (folder / name).stat().st_size:
            raise ValueError(f"Empty Senate vote {roll}")
    (folder / "term.txt").write_text(f"{congress} {session}\n")
    print(f"Senate {congress}/{session}, menu rolls {len(rolls)}, probe={probe}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--probe", action="store_true")
    args = parser.parse_args()
    fetch(args.folder, probe=args.probe)
