#!/usr/bin/env python3
"""Installs Crew from this folder (a git clone): the layout and its mods into herdr's home, then the kit (scripts and
Claude Code skills). macOS, Linux, Windows. Usually you don't need this: copy layouts/ and mods/ into herdr (or let
your agent add it from herdr.dev), switch to the layout, and the Crew onboarding Lead sets the rest up.

  python3 install.py [--upgrade] [--statusline] [--rules] [--hooks]      (Windows: python install.py ...)
Without --upgrade, a crew layout or mod you already have that differs is kept as it is."""
import filecmp, os, pathlib, shutil, subprocess, sys, time

HERE = pathlib.Path(__file__).resolve().parent
APP = pathlib.Path(os.environ.get("HERDR_APP_HOME") or pathlib.Path.home() / ".config" / "herdr-app")
STAMP = time.strftime("%Y%m%d-%H%M%S")
SKIP = {".DS_Store", "__pycache__", "gpui-kit.d.ts", "jsconfig.json"}


def same(a, b):
    if a.is_file():
        return b.is_file() and filecmp.cmp(a, b, shallow=False)
    files = [f for f in a.rglob("*") if f.is_file() and not SKIP & set(f.parts)]
    return all(same(f, b / f.relative_to(a)) for f in files)


def place(rel, upgrade):
    src, dst = HERE / rel, APP / rel
    if dst.exists():
        if same(src, dst):
            return
        if not upgrade:
            print(f"kept (differs): {dst}  (--upgrade replaces it)")
            return
        bak = APP / ".crew-backup" / STAMP / rel  # outside mods/, so herdr doesn't load the backup as a mod
        bak.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(dst), str(bak))
    dst.parent.mkdir(parents=True, exist_ok=True)
    (shutil.copytree(src, dst, ignore=shutil.ignore_patterns(*SKIP)) if src.is_dir() else shutil.copy2(src, dst))
    print(f"  {dst}")


if __name__ == "__main__":
    if {"-h", "--help"} & set(sys.argv):
        sys.exit(print(__doc__))
    upgrade = "--upgrade" in sys.argv
    print("herdr layout and mods ->", APP)
    place("layouts/crew.json", upgrade)
    for m in ("crew-sidebar", "crew-board", "crew-prs"):
        place(f"mods/{m}", upgrade)
    if shutil.which("herdr-app"):
        for m in ("crew-sidebar", "crew-board", "crew-prs"):
            r = subprocess.run(["herdr-app", "check", str(APP / "mods" / m)], capture_output=True, text=True)
            print(f"check {m}: {'ok' if r.returncode == 0 else 'FAILED'}")
    subprocess.run([sys.executable, str(HERE / "mods" / "crew-sidebar" / "kit" / "install.py"), *sys.argv[1:]])
    print("Switch to the layout (Ctrl+Shift+L): the Crew onboarding Lead checks the rest with you.")
