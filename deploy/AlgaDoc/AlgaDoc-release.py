"""Generate the Vercel project from the exact files staged for an AlgaDoc release."""
import filecmp
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
SITE = "AlgaDoc-site"
INPUTS = ["deploy/AlgaDoc", "design/globe", "design/AlgaDoc-logo", "modules"]


def git(*args, **kwargs):
    return subprocess.check_output(["git", *args], cwd=ROOT, **kwargs)


def files(root):
    if root.is_symlink():
        raise RuntimeError(f"Unexpected symlink: {root}")
    result = set()
    for path in root.rglob("*"):
        if path.is_symlink():
            raise RuntimeError(f"Unexpected symlink: {path}")
        if path.is_file():
            result.add(path.relative_to(root))
    return result


def main():
    if sys.argv[1:] not in ([], ["--check"]):
        raise SystemExit("Usage: python3 deploy/AlgaDoc/AlgaDoc-release.py [--check]")
    check = "--check" in sys.argv
    target = ROOT / SITE
    if git("diff", "--name-only", "--", SITE):
        raise SystemExit("Unstaged edits in AlgaDoc-site. Preserve them before regenerating.")
    tracked = {Path(os.fsdecode(p)) for p in git("ls-files", "-z", "--", SITE).split(b"\0") if p}
    existing = files(target)
    if any(Path(SITE) / p not in tracked for p in existing):
        raise SystemExit("Unexpected untracked files in AlgaDoc-site. Inspect before regenerating.")
    env = dict(os.environ, GIT_LFS_SKIP_SMUDGE="1", PYTHONDONTWRITEBYTECODE="1")
    with tempfile.TemporaryDirectory(prefix="AlgaDoc-release-") as work:
        src = Path(work) / "source"
        out = Path(work) / SITE
        src.mkdir()
        paths = git("ls-files", "-z", "--", *INPUTS)
        git("checkout-index", "-z", "--stdin", f"--prefix={src}/", input=paths, env=env)
        files(src)
        subprocess.run([sys.executable, "-B", str(src / "deploy/AlgaDoc/build.py"), str(out)],
                       cwd=src, check=True, env=env)
        (out / ".algadoc-stage").unlink()
        config = json.loads((out / "vercel.json").read_text())
        if config.get("outputDirectory") != "public":
            raise ValueError("AlgaDoc must only serve the public directory")
        for name in ("api/index.py", "public/index.html", "public/AlgaDoc-support.json",
                     "requirements.txt", "modules/outlook/forecast.py"):
            if not (out / name).is_file():
                raise FileNotFoundError(name)
        built = files(out)
        for path in built:
            if (any(p.startswith(".") and p != ".python-version" for p in path.parts)
                    or path.suffix.lower() in {".sqlite3", ".pem", ".key", ".log", ".pyc"}):
                raise ValueError(f"Unpublishable file: {path}")
            with (out / path).open("rb") as f:
                if f.read(80).startswith(b"version https://git-lfs.github.com/spec/"):
                    raise ValueError(f"LFS pointer in release: {path}")
        changed = [p for p in sorted(built)
                   if p not in existing or not filecmp.cmp(out / p, target / p, shallow=False)]
        stale = existing - built
        print(f"{len(built)} release files, {len(changed)} changed, {len(stale)} obsolete")
        if check:
            if stale or changed:
                raise SystemExit("AlgaDoc-site is out of sync with the Git index")
            return
        for path in changed:
            dest = target / path
            dest.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(out / path, dest)
        for path in stale:
            (target / path).unlink()
        git("add", "-A", "--", SITE)
        if {Path(os.fsdecode(p)).relative_to(SITE) for p in
                git("ls-files", "-z", "--", SITE).split(b"\0") if p} != built:
            raise SystemExit("The staged set does not match the verified AlgaDoc release")


if __name__ == "__main__":
    main()
