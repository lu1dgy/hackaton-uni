"""Back up selected scientific inputs, and verify or restore them away from live data."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = ROOT / "AlgaDoc-archive"
CACHE = Path.home() / ".cache/algadoc"
MANIFEST = "AlgaDoc-inputs.json"
GROUPS = {
    "observations": """olci/**/*.json olci/**/*.json.gz temp/**/*.json temp/**/*.json.gz
        modis/*.npz processed-*.json ndci/* frame*_* p[0-9]* field-points/*.json
        field-points/*.gz shore/*.gz extra-geometry.json interior.json names.json
        AlgaDoc-hydrodynamics/links.json AlgaDoc-hydrodynamics/remotesensing.json
        AlgaDoc-hydrodynamics/schema.json AlgaDoc-hydrodynamics/satellite_metadata.json
        AlgaDoc-hydrodynamics/scenes/**/*.json AlgaDoc-hydrodynamics/coast/*.json
        AlgaDoc-hydrodynamics/modelled/**/*.json""",
    "weather": "power/*.npz era5/*.gz now_*.gz ec46_*.gz",
    "stations": """wqp/*.csv.gz wqp/*.zip wqp/station-link.json on0 geneva.mat genheat.mat
        genvel rusvel ndcurrent klevel nowcast.nc stone.tar.gz erie.tar.gz nla22_*.csv
        reservoir_altimeter_.csv reservoir_points.zip sisagua.zip GLORIA.zip Bristol.zip
        bjcs3rsfph.zip j6tnxksy22.zip y69f3ytz8m.zip""",
    "reference": """hylak_id.zip hylak_id_description.csv countries.data gemmeta GFQA.zip
        vic7.web victoria.xlsx china.xlsx new*.xlsx new*.csv zenMOD2 Readme_part2.md""",
    "training": "matrix.npy glcd-matrix*/*.npy modstudy.npy",
    "monitoring": "environment/*.csv environment/*.json environment/*.gz",
    "parallel": """AlgaDoc-field/AlgaDoc-*.json AlgaDoc-field/AlgaDoc-*.csv AlgaDoc-field/AlgaDoc-*.tab
        AlgaDoc-global3/ready/*.npz AlgaDoc-global3/ready/AlgaDoc-manifest.json AlgaDoc-global3/AlgaDoc-zen3.json
        AlgaDoc-optical/AlgaDoc-stage2/lakes/*/AlgaDoc-polygon.json AlgaDoc-optical/AlgaDoc-stage2/lakes/*/AlgaDoc-*.json.gz
        AlgaDoc-optical/AlgaDoc-stage4/AlgaDoc-stations-*.json.gz
        AlgaDoc-field/AlgaDoc-*.npz AlgaDoc-field/AlgaDoc-*.xlsx AlgaDoc-field/AlgaDoc-*.bin
        AlgaDoc-field/AlgaDoc-v2-tana.zip AlgaDoc-levels/AlgaDoc-lake*.txt
        AlgaDoc-levels/AlgaDoc-WATER-MONITOR.*.xlsx AlgaDoc-mixing/AlgaDoc-*.json
        AlgaDoc-optical/lakes/**/* AlgaDoc-optical/api/**/* AlgaDoc-optical/ranges/**/*.bin
        AlgaDoc-optical/AlgaDoc-queue*.json AlgaDoc-learning/AlgaDoc-inputs.zip
        AlgaDoc-learning/AlgaDoc-*.json.gz""",
}
SENSITIVE = re.compile(rb"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY|github_pat_[A-Za-z0-9_]{24,}|"
                       rb"gh[pousr]_[A-Za-z0-9]{30,}|[?&](?:sig|token|access_token|X-Amz-Signature)="
                       rb"[^&\s\x22]{15,}|Bearer [A-Za-z0-9_-]{20,}|AKIA[A-Z0-9]{16}")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def snapshot(folder, groups=None):
    folder.mkdir(parents=True, exist_ok=True)
    if any(folder.iterdir()):
        raise ValueError("Choose an empty snapshot directory")
    record = {}
    for group, patterns in GROUPS.items():
        if groups and group not in groups:
            continue
        base = CACHE / ("parallel" if group == "parallel" else "research")
        paths = sorted({p for pattern in patterns.split() for p in base.glob(pattern)
                        if p.is_file() and not p.name.startswith(".")
                        and p.suffix not in (".tmp", ".part", ".lock", ".header", ".log")})
        if not paths:
            continue
        name = f"AlgaDoc-{group}.tar.gz"
        out = folder / name
        with out.open("xb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw,
                compresslevel=3, mtime=0) as gzip_file, tarfile.open(fileobj=gzip_file, mode="w|") as tar:
            for path in paths:
                if path.is_symlink() or not path.resolve().is_relative_to(base.resolve()):
                    raise ValueError(path.name)
                before = path.stat()
                data = path.read_bytes()
                if len(data) != before.st_size or path.stat().st_mtime_ns != before.st_mtime_ns:
                    raise ValueError(f"Source changed during copy: {path.name}")
                if path.suffix not in {".bin", ".npy", ".npz", ".zip", ".xlsx", ".mat", ".nc"}:
                    check = gzip.decompress(data) if data.startswith(b"\x1f\x8b") else data
                    if SENSITIVE.search(check):
                        raise ValueError(f"Review sensitive content in {path.name}")
                info = tarfile.TarInfo(path.relative_to(CACHE).as_posix())
                info.size = len(data)
                info.mode = 0o600
                tar.addfile(info, io.BytesIO(data))
        record[name] = dict(sha256=digest(out), bytes=out.stat().st_size, files=len(paths))
        print(group, record[name]["files"], record[name]["bytes"], flush=True)
    glcd = [] if groups else sorted((CACHE / "research").glob("000????-000????.tar.zst"))
    for source in glcd:
        expected = json.loads((CACHE / "research/zenMOD2").read_text())["files"]
        entry = next(r for r in expected if r["key"] == source.name)
        with source.open("rb") as f:
            if entry["size"] != source.stat().st_size or entry["checksum"] != "md5:" + hashlib.file_digest(f, "md5").hexdigest():
                raise ValueError(f"Incomplete GLCD archive: {source.name}")
        name = "AlgaDoc-" + source.name
        shutil.copyfile(source, folder / name)
        record[name] = dict(sha256=digest(folder / name), bytes=entry["size"], files=1)
    if groups and len(record) != len(set(groups)):
        raise ValueError("Requested input group missing or empty")
    (folder / MANIFEST).write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")


def verify(folder, dest):
    records = json.loads((folder / MANIFEST).read_text())
    if dest is not None:
        dest.mkdir(parents=True, exist_ok=False)
    for name, info in records.items():
        if Path(name).name != name or not name.startswith("AlgaDoc-"):
            raise ValueError(name)
        path = folder / name
        oid = info["sha256"]
        if not re.fullmatch(r"[a-f0-9]{64}", oid):
            raise ValueError("Invalid archive digest")
        if path.stat().st_size < 256 and path.read_bytes().startswith(b"version https://git-lfs.github.com/spec/v1"):
            pointer = f"version https://git-lfs.github.com/spec/v1\noid sha256:{oid}\nsize {info['bytes']}\n"
            if path.read_text() != pointer:
                raise ValueError(f"LFS pointer differs from manifest: {name}")
            # An optional archive may be available locally without a second working-tree copy.
            store = subprocess.check_output(["git", "rev-parse", "--git-common-dir"], cwd=ROOT, text=True).strip()
            path = ROOT / store / "lfs/objects" / oid[:2] / oid[2:4] / oid
            if not path.is_file():
                raise FileNotFoundError(f"Fetch AlgaDoc-archive through Git LFS before restoring {name}")
        if path.stat().st_size != info["bytes"] or digest(path) != info["sha256"]:
            raise ValueError(f"Missing LFS data or corrupted file: {name}")
        if name.endswith(".tar.zst"):
            if dest is not None:
                (dest / "research").mkdir(exist_ok=True)
                shutil.copyfile(path, dest / "research" / name.removeprefix("AlgaDoc-"))
        else:
            count = 0
            with tarfile.open(path, "r|gz") as tar:
                for obj in tar:
                    parts = Path(obj.name).parts
                    if not obj.isfile() or not parts or parts[0] not in ("research", "parallel") or ".." in parts:
                        raise ValueError(obj.name)
                    if dest is not None:
                        target = dest / obj.name
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with target.open("xb") as output:
                            shutil.copyfileobj(tar.extractfile(obj), output)
                    count += 1
            if count != info["files"]:
                raise ValueError(name)
    print("Validated", len(records), "archives,", sum(i["bytes"] for i in records.values()), "bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, default=ARCHIVE)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--restore", type=Path)
    action.add_argument("--create", action="store_true")
    parser.add_argument("--groups", choices=sorted(GROUPS), nargs="+",
                        help="Create only selected input archives in an empty directory, without GLCD")
    args = parser.parse_args()
    if args.groups and not args.create:
        parser.error("--groups requires --create")
    if args.create:
        snapshot(args.folder, args.groups)
    verify(args.folder, args.restore)
