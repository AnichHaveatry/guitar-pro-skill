#!/usr/bin/env python
"""Create or compare a job-directory copy of the toolkit (scripts/, data/, examples/, node_modules).

Usage:
  python -I <skill>/scripts/job_copy.py <job_dir>          # -> <job_dir>/toolkit/{scripts,data,examples,node_modules}
  python -I <skill>/scripts/job_copy.py <job_dir> --diff   # list how the job copy differs from the skill

Run every job command from <job_dir> using toolkit/scripts/... (examples live in toolkit/examples/).
Edit the job copy freely while working on the score; the installed skill stays untouched. At
wrap-up use --diff, write a change note, and ask the user whether to merge the changes back into
the skill.
"""
import filecmp
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent
COPIED = ("scripts", "data", "examples")


def _hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _files(root):
    out = {}
    if not root.exists():
        return out
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        rel = p.relative_to(root)
        if "__pycache__" in rel.parts or p.suffix in (".pyc", ".pyo"):
            continue
        out[rel.as_posix()] = p
    return out


def _ignore(_dir, names):
    return [n for n in names if n in ("__pycache__", "node_modules") or n.endswith((".pyc", ".pyo"))]


def _link_node_modules(toolkit, src):
    link = toolkit / "node_modules"
    if link.exists():
        return "kept"
    try:
        os.symlink(str(src), str(link), target_is_directory=True)
        return "symlink"
    except OSError:
        pass
    if os.name == "nt":
        r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(src)], capture_output=True)
        if r.returncode == 0 and link.exists():
            return "junction"
    shutil.copytree(str(src), str(link))
    return "copied"


def create(job_dir):
    toolkit = Path(job_dir).resolve() / "toolkit"
    toolkit.mkdir(parents=True, exist_ok=True)
    for name in COPIED:
        dst = toolkit / name
        if dst.exists():
            shutil.rmtree(str(dst))
        shutil.copytree(str(SKILL / name), str(dst), ignore=_ignore)
    src_nm = SKILL / "node_modules"
    mode = _link_node_modules(toolkit, src_nm) if src_nm.exists() else "missing"
    print(f"toolkit: {toolkit}")
    for name in COPIED:
        print(f"  {name}/ -> {toolkit / name}")
    print(f"  node_modules: {mode}")
    print(f"run tools as: python -I {toolkit / 'scripts' / 'pdf_transcribe.py'} ... ; node {toolkit / 'scripts' / 'gp_from_pdf_model.mjs'} ...")


def diff(job_dir):
    toolkit = Path(job_dir).resolve() / "toolkit"
    if not toolkit.exists():
        print(f"no toolkit copy at {toolkit}; run job_copy.py {job_dir} first")
        return 2
    changed = 0
    for name in COPIED:
        src, dst = _files(SKILL / name), _files(toolkit / name)
        for rel in sorted(set(src) | set(dst)):
            tag = None
            if rel not in dst:
                tag = "missing-in-job"
            elif rel not in src:
                tag = "only-in-job"
            elif not filecmp.cmp(src[rel], dst[rel], shallow=False):
                tag = "changed"
            if tag:
                changed += 1
                print(f"{tag}: {name}/{rel}")
    print(f"{changed} differing file(s) in {toolkit}")
    return 0


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__.strip())
        return 0
    job_dir, rest = args[0], args[1:]
    if "--diff" in rest:
        return diff(job_dir)
    create(job_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
