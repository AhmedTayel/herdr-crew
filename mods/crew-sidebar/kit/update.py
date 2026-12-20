#!/usr/bin/env python3
"""Updates Crew to the latest version on GitHub. Plain Python: no agent, no tokens. macOS, Linux, Windows, WSL.
The sidebar's "Crew update" chip opens a tab that runs this; you can also run it yourself:

  update.py            show what is new and what will change, ask, then update
  update.py --yes      update without asking
  update.py --check    only say whether an update exists (exit 0: up to date, 10: update available)
  update.py --force    reinstall even if the version is the same

What it does:
  1. downloads the repo's main branch as a zip
  2. backs up the installed layout and mods to <herdr home>/.crew-backup/<time>/, outside mods/, so herdr
     doesn't load the backups
  3. replaces the layout and the three mods; if you edited any of these files, your copy is in that backup
  4. runs the new kit installer with --upgrade, which keeps every replaced script as <file>.bak-<time>; your
     boards, inbox, registry and config.json are never touched
  5. the Crew relay and PR watcher restart themselves on the new code within a couple of minutes
Python 3.9+, no dependencies."""
import io, json, os, pathlib, re, shutil, subprocess, sys, tempfile, time, urllib.request, zipfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

KIT = pathlib.Path(__file__).resolve().parent
SIDEBAR = KIT.parent                     # <herdr home>/mods/crew-sidebar
APP = SIDEBAR.parent.parent              # <herdr home>
MODS = ("crew-sidebar", "crew-board", "crew-prs")
SKIP = {"__pycache__", ".DS_Store", "gpui-kit.d.ts", "jsconfig.json"}
STAMP = time.strftime("%Y%m%d-%H%M%S")


def meta(folder):
    try:
        return json.loads((folder / "mod.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def ver(s):
    return tuple(int(x) for x in re.findall(r"\d+", s or "0")[:3])


def download(repo):
    url = f"https://codeload.github.com/{repo}/zip/refs/heads/main"
    req = urllib.request.Request(url, headers={"User-Agent": "crew-updater"})
    with urllib.request.urlopen(req, timeout=60) as r:
        data = r.read()
    out = pathlib.Path(tempfile.mkdtemp(prefix="crew-update-"))
    zipfile.ZipFile(io.BytesIO(data)).extractall(out)
    return next(p for p in out.iterdir() if p.is_dir()), out


def files(root):
    if not root.exists():
        return {}
    if root.is_file():
        return {"": root.read_bytes()}
    return {str(f.relative_to(root)): f.read_bytes() for f in root.rglob("*")
            if f.is_file() and not SKIP & set(f.relative_to(root).parts)}


def changes(new_root):
    """[(path, what)] for the layout and mods: new, changed or removed files."""
    out = []
    for rel in ["layouts/crew.json"] + [f"mods/{m}" for m in MODS]:
        a, b = files(APP / rel), files(new_root / rel)
        for k in sorted(set(a) | set(b)):
            name = f"{rel}/{k}" if k else rel
            if k not in a:
                out.append((name, "new"))
            elif k not in b:
                out.append((name, "removed"))
            elif a[k] != b[k]:
                out.append((name, "changed"))
    return out


def notes(new_root, since):
    """The CHANGELOG.md sections newer than the installed version."""
    try:
        text = (new_root / "CHANGELOG.md").read_text(encoding="utf-8")
    except OSError:
        return ""
    keep, out = False, []
    for line in text.splitlines():
        m = re.match(r"^##\s*\[?v?(\d+\.\d+\.\d+)", line)
        if m:
            keep = ver(m.group(1)) > ver(since)
        if keep:
            out.append(line)
    return "\n".join(out).strip()


def backup():
    dest = APP / ".crew-backup" / STAMP
    for rel in ["layouts/crew.json"] + [f"mods/{m}" for m in MODS]:
        src = APP / rel
        if src.exists():
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            if src.is_dir():
                shutil.copytree(src, dest / rel, ignore=shutil.ignore_patterns(*SKIP))
            else:
                shutil.copy2(src, dest / rel)
    return dest


def replace(new_root):
    shutil.copy2(new_root / "layouts" / "crew.json", APP / "layouts" / "crew.json")
    for m in MODS:
        src, dst = new_root / "mods" / m, APP / "mods" / m
        # Overwrite in place, then drop files the new version no longer has: herdr keeps the folder loaded.
        for f in src.rglob("*"):
            if f.is_file() and not SKIP & set(f.relative_to(src).parts):
                (dst / f.relative_to(src)).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, dst / f.relative_to(src))
        keep = set(files(src))
        for f in list(dst.rglob("*")):
            rel = f.relative_to(dst)
            if f.is_file() and not SKIP & set(rel.parts) and str(rel) not in keep:
                f.unlink()


def main(argv):
    flags = set(argv)
    if {"-h", "--help"} & flags:
        print(__doc__)
        return 0
    mine = meta(SIDEBAR)
    repo, have = mine.get("repo"), mine.get("version", "0.0.0")
    if not repo:
        print("This Crew has no repo in mods/crew-sidebar/mod.json, so it can't update itself.")
        return 1
    print(f"Crew {have}: checking github.com/{repo} ...")
    try:
        new_root, tmp = download(repo)
    except Exception as e:
        print(f"Could not download the update: {e}")
        return 1
    try:
        latest = meta(new_root / "mods" / "crew-sidebar").get("version", "0.0.0")
        if ver(latest) <= ver(have) and "--force" not in flags:
            print(f"Up to date: {have} is the latest version.")
            return 0
        if "--check" in flags:
            print(f"Update available: {have} -> {latest}")
            return 10
        print(f"\nCrew {have} -> {latest}\n")
        n = notes(new_root, have)
        if n:
            print(n + "\n")
        ch = changes(new_root)
        print(f"Files that change in {APP}: {len(ch)}")
        for name, what in ch[:40]:
            print(f"  {what:<8} {name}")
        if len(ch) > 40:
            print(f"  ... and {len(ch) - 40} more")
        print("\nIf you edited any of these, your version goes to the backup. Scripts in ~/orchestrator that you"
              "\nedited are kept as <file>.bak-<time>. Boards, inbox, registry and config.json are not touched.")
        if "--yes" not in flags:
            try:
                if input("\nUpdate now? [Y/n] ").strip().lower() not in ("", "y", "yes"):
                    print("Not updated.")
                    return 0
            except EOFError:
                return 0
        dest = backup()
        print(f"backup: {dest}")
        replace(new_root)
        print("layout and mods: updated")
        sys.stdout.flush()
        r = subprocess.run([sys.executable, str(new_root / "mods" / "crew-sidebar" / "kit" / "install.py"), "--upgrade"],
                           env={**os.environ, "CREW_UPDATING": "1"})
        if r.returncode:
            print(f"The kit installer failed (exit {r.returncode}). The old layout and mods are in {dest}.")
            return r.returncode
        if shutil.which("herdr-app"):
            for m in MODS:
                c = subprocess.run(["herdr-app", "check", str(APP / "mods" / m)], capture_output=True, text=True)
                print(f"check {m}: {'ok' if c.returncode == 0 else 'FAILED: ' + (c.stderr or c.stdout).strip()[-300:]}")
        print(f"\nCrew {latest} is installed. The relay and PR watcher restart on the new code by themselves."
              "\nYou can close this tab.")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
