#!/usr/bin/env python3
"""Validate and rebuild DianDa competition archives from current source outputs."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
SUBMISSION = ROOT / "submission"
STATIC_DIR = SUBMISSION / "dianda-static"
STATIC_ZIP = SUBMISSION / "dianda-static.zip"
SKILL_DIR = SUBMISSION / "dianda-skill"
SKILL_ZIP = SUBMISSION / "dianda-skill.zip"


def run(*args: str, cwd: Path = ROOT) -> None:
    subprocess.run(args, cwd=cwd, check=True)


def rebuild_static() -> None:
    run("npm", "run", "build:static", cwd=FRONTEND)
    if STATIC_DIR.exists():
        shutil.rmtree(STATIC_DIR)
    STATIC_DIR.mkdir(parents=True)
    shutil.copytree(FRONTEND / "dist", STATIC_DIR, dirs_exist_ok=True)
    shutil.copy2(FRONTEND / "package.json", STATIC_DIR / "package.json")
    if STATIC_ZIP.exists():
        STATIC_ZIP.unlink()
    with zipfile.ZipFile(STATIC_ZIP, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(STATIC_DIR.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(STATIC_DIR))


def rebuild_skill() -> None:
    if SKILL_ZIP.exists():
        SKILL_ZIP.unlink()
    with zipfile.ZipFile(SKILL_ZIP, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(SKILL_DIR.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(SKILL_DIR))


def validate_static() -> dict:
    assert STATIC_ZIP.stat().st_size <= 50 * 1024 * 1024
    with zipfile.ZipFile(STATIC_ZIP) as archive:
        assert archive.testzip() is None
        names = set(archive.namelist())
        assert "index.html" in names and "package.json" in names
        package = json.loads(archive.read("package.json"))
        assert package.get("name") and package.get("version")
        html = archive.read("index.html").decode("utf-8")
        referenced = {name.removeprefix("./") for name in re.findall(r"(?:src|href)=\"(\./assets/[^\"]+)\"", html)}
        actual_assets = {name for name in names if name.startswith("assets/")}
        assert referenced == actual_assets, (referenced, actual_assets)
        assert all(not name.startswith("/") and ".." not in Path(name).parts for name in names)
        assert not any("node_modules" in name or name.endswith((".tsx", ".jsx")) for name in names)
    return {"bytes": STATIC_ZIP.stat().st_size, "entries": len(names), "assets": sorted(actual_assets)}


def validate_skill() -> dict:
    assert SKILL_ZIP.stat().st_size <= 2 * 1024 * 1024
    with zipfile.ZipFile(SKILL_ZIP) as archive:
        assert archive.testzip() is None
        names = archive.namelist()
        assert names.count("SKILL.md") == 1
        text = archive.read("SKILL.md").decode("utf-8")
        match = re.search(r"^name:\s*([a-z0-9]+(?:-[a-z0-9]+)*)\s*$", text, re.M)
        assert match and match.group(1) == SKILL_ZIP.stem
        description = re.search(r"^description:\s*(.+)$", text, re.M)
        assert description and 0 < len(description.group(1)) <= 1024
        assert all(not name.startswith("/") and ".." not in Path(name).parts for name in names)
    return {"bytes": SKILL_ZIP.stat().st_size, "entries": len(names), "name": match.group(1)}


def main() -> None:
    rebuild_static()
    rebuild_skill()
    checks = {"static": validate_static(), "skill": validate_skill()}
    hashes = []
    for path in (STATIC_ZIP, SKILL_ZIP):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        hashes.append(f"{digest}  submission/{path.name}")
    (SUBMISSION / "SHA256SUMS.txt").write_text("\n".join(hashes) + "\n", encoding="utf-8")
    (SUBMISSION / "package-validation.json").write_text(
        json.dumps(checks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(checks, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
