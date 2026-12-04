#!/usr/bin/env python3
"""Build a secret-free ECS deployment archive using only the standard library.

Run ``python3 scripts/ecs/package_release.py --self-test`` to test without a
frontend build, Git checkout, Docker installation, or network access.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

ROOT = "dianda-release"
DIST = PurePosixPath("frontend/dist")
APP_DIR = PurePosixPath("backend/app")
RELEASE_JSON = PurePosixPath("release.json")
VERSION = "0.1.0"

# Source files are deliberately allowlisted. Their destination is the flat
# deployment root expected by the ECS install and deployment agent.
SOURCE_FILES = {
    "backend/requirements.txt": "backend/requirements.txt",
    "deploy/Caddyfile": "Caddyfile",
    "deploy/Dockerfile.backend": "Dockerfile.backend",
}
REQUIRED_SCRIPTS = ("deploy-agent.sh", "backup_sqlite.py", "install-agent.sh", "bootstrap-cloud-shell.sh")
FORBIDDEN_DIRS = {
    ".git", ".github", ".venv", "venv", "node_modules", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "data", "dist",
    "build", "coverage", ".idea", ".vscode",
}
FORBIDDEN_SUFFIXES = {
    ".db", ".db-wal", ".db-shm", ".sqlite", ".sqlite3", ".pyc", ".pyo",
    ".pem", ".key", ".p12", ".pfx", ".jks", ".keystore", ".log",
}
TEXT_SUFFIXES = {
    ".py", ".sh", ".yml", ".yaml", ".json", ".html", ".js", ".mjs",
    ".cjs", ".css", ".txt", ".md", ".toml", ".ini", ".cfg",
}
# Fail closed on recognizable credentials without printing matched values.
SECRET_PATTERNS = (
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----"),
    re.compile(r"\b(?:sk|rk)-(?:proj-)?[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{20,}\b"),
)


def is_forbidden_name(name: str) -> bool:
    lowered = name.lower()
    parts = PurePosixPath(lowered).parts
    if any(part in FORBIDDEN_DIRS for part in parts):
        return True
    if lowered == ".env" or lowered.startswith(".env.") or lowered.endswith(".env"):
        return True
    if lowered in {"npm-debug.log", "yarn-error.log", "pnpm-debug.log"}:
        return True
    if any(lowered.endswith(suffix) for suffix in FORBIDDEN_SUFFIXES):
        return True
    # Private configuration/certificate/key material is never release content.
    return bool(re.search(r"(?:^|[._-])(?:secrets?|credentials?|private[._-]?key)(?:[._-]|$)", lowered))


def source_files(source: Path, relative: PurePosixPath) -> list[PurePosixPath]:
    """Return a sorted recursive allowlist, refusing links and unsafe artifacts."""
    path = source.joinpath(*relative.parts)
    if path.is_symlink():
        raise ValueError(f"Symbolic links are not allowed in releases: {relative}")
    if not path.is_dir():
        raise ValueError(f"Required release directory is missing: {relative}")
    result: list[PurePosixPath] = []
    for current, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not is_forbidden_name(d))
        for name in sorted(files):
            candidate = Path(current) / name
            member = PurePosixPath(candidate.relative_to(source).as_posix())
            if candidate.is_symlink():
                raise ValueError(f"Symbolic links are not allowed in releases: {member}")
            if is_forbidden_name(name):
                # Local databases/caches/keys are excluded; they are never read.
                continue
            if not candidate.is_file():
                raise ValueError(f"Release path must be a regular file: {member}")
            result.append(member)
    if not result:
        raise ValueError(f"Release directory is empty: {relative}")
    return sorted(result, key=lambda item: item.as_posix())


def scan_text_for_secrets(data: bytes, member: PurePosixPath) -> None:
    path = PurePosixPath(member)
    if path.suffix.lower() not in TEXT_SUFFIXES:
        return
    if b"\x00" in data:
        raise ValueError(f"Unexpected binary text file: {member}")
    text = data.decode("utf-8")
    if any(pattern.search(text) for pattern in SECRET_PATTERNS):
        raise ValueError(f"Potential credential found in release file: {member}")


def validate_compose(compose: str) -> None:
    """Validate the known deployment contract without requiring Docker/PyYAML."""
    if re.search(r"(?m)^\s*build_context\s*:", compose):
        raise ValueError("Generated Compose must use Docker's 'context' key")
    if not re.search(r"(?m)^\s{6}context:\s*\.\s*(?:#.*)?$", compose):
        raise ValueError("Generated Compose backend build context must be '.'")
    if not re.search(r"(?m)^\s{6}dockerfile:\s*Dockerfile\.backend\s*(?:#.*)?$", compose):
        raise ValueError("Generated Compose dockerfile must be 'Dockerfile.backend'")
    if not re.search(r"(?m)^\s{8}PIP_INDEX_URL:\s*\$\{PIP_INDEX_URL:-https://pypi\.org/simple\}\s*$", compose):
        raise ValueError("Generated Compose must expose the PIP_INDEX_URL build argument")
    if not re.search(r"(?m)^\s+- \./frontend:/srv/frontend:ro\s*(?:#.*)?$", compose):
        raise ValueError("Generated Compose must mount './frontend:/srv/frontend:ro'")
    if "./Caddyfile:/etc/caddy/Caddyfile:ro" not in compose:
        raise ValueError("Generated Compose must mount './Caddyfile'")


def render_compose(source: bytes) -> bytes:
    """Adapt the existing Compose template to the flattened release layout.

    All services, volumes, health-relevant settings, and environment names are
    retained. Only the build-context/dockerfile and relative mount paths change.
    """
    text = source.decode("utf-8")
    if not re.search(r"(?m)^  backend:\s*$", text) or not re.search(r"(?m)^    build:\s*$", text):
        raise ValueError("Source docker-compose.yml does not have the expected backend build service")
    updated = text.replace("context: ..", "context: .", 1)
    updated = updated.replace("dockerfile: deploy/Dockerfile.backend", "dockerfile: Dockerfile.backend", 1)
    updated = updated.replace("./Caddyfile:/etc/caddy/Caddyfile:ro", "./Caddyfile:/etc/caddy/Caddyfile:ro", 1)
    if updated == text:
        raise ValueError("Source docker-compose.yml did not contain the expected deployment paths")
    validate_compose(updated)
    return updated.encode("utf-8")


def git_commit(project_root: Path) -> str:
    try:
        result = subprocess.run(
            ["git", "-C", str(project_root), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise ValueError("Pass --commit when the project is not a Git checkout") from exc
    commit = result.stdout.strip()
    if not re.fullmatch(r"[0-9a-fA-F]{7,40}", commit):
        raise ValueError("Git did not return a valid commit SHA")
    return commit


def read_source(root: Path, relative: str) -> tuple[bytes, int]:
    path = root / relative
    if path.is_symlink():
        raise ValueError(f"Symbolic links are not allowed in releases: {relative}")
    if not path.is_file():
        raise ValueError(f"Required release file is missing: {relative}")
    data = path.read_bytes()
    scan_text_for_secrets(data, PurePosixPath(relative))
    return data, path.stat().st_mode & 0o777


def build_release(
    project_root: Path,
    output_dir: Path,
    commit: str,
    version: str = VERSION,
    timestamp: str | None = None,
) -> tuple[Path, Path, Path]:
    """Create the archive, sidecar metadata, and SHA256SUMS; return their paths."""
    root = project_root.resolve()
    output = output_dir.resolve()
    commit = commit.lower()
    if not re.fullmatch(r"[0-9a-f]{7,40}", commit):
        raise ValueError("--commit must be a 7-40 character hexadecimal SHA")
    if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z._+-]*", version):
        raise ValueError("--version contains unsupported characters")

    built_at = timestamp or datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    metadata = {
        "commit": commit,
        "version": version,
        "build_time": built_at,
        "archive_root": ROOT,
        "frontend_mode": "online",
    }
    metadata_bytes = (json.dumps(metadata, ensure_ascii=False, indent=2) + "\n").encode("utf-8")

    members: dict[PurePosixPath, bytes] = {}
    modes: dict[PurePosixPath, int] = {}
    for source, destination in SOURCE_FILES.items():
        members[PurePosixPath(destination)] = read_source(root, source)[0]
    for name in REQUIRED_SCRIPTS:
        relative = PurePosixPath("scripts/ecs") / name
        data, mode = read_source(root, relative.as_posix())
        members[relative] = data
        modes[relative] = mode
    for relative in source_files(root, APP_DIR):
        members[relative] = root.joinpath(*relative.parts).read_bytes()
    for relative in source_files(root, DIST):
        data = root.joinpath(*relative.parts).read_bytes()
        scan_text_for_secrets(data, relative)
        # Retain the original online build and expose it at the path mounted by
        # the Compose file in the release root.
        destination = PurePosixPath("frontend") / relative.relative_to(DIST)
        members[destination] = data
    members[RELEASE_JSON] = metadata_bytes

    compose_data, _ = read_source(root, "deploy/docker-compose.yml")
    members[PurePosixPath("docker-compose.yml")] = render_compose(compose_data)
    for relative in members:
        scan_text_for_secrets(members[relative], relative)
        source_mode = modes.get(relative, 0o644)
        # Preserve executability, but never carry setuid/setgid bits.
        modes[relative] = (source_mode if relative in modes else 0o644) & 0o755
        if relative.suffix == ".sh" and relative.as_posix().startswith("scripts/ecs/"):
            modes[relative] |= 0o755

    archive_name = f"dianda-release-{commit[:8]}.tar.gz"
    archive_path = output / archive_name
    checksum_path = output / "SHA256SUMS"
    metadata_path = output / "release.json"
    output.mkdir(parents=True, exist_ok=True)

    # Fixed mtimes and normalized ownership make repeat builds byte-identical.
    try:
        epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "0"))
    except ValueError as exc:
        raise ValueError("SOURCE_DATE_EPOCH must be an integer") from exc

    fd, temp_name = tempfile.mkstemp(prefix=".dianda-release-", suffix=".tar.gz", dir=output)
    temp_archive = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=epoch) as compressed:
                with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as archive:
                    directories = {PurePosixPath(".")}
                    for relative in members:
                        parent = relative.parent
                        while parent != PurePosixPath("."):
                            directories.add(ROOT / parent)
                            parent = parent.parent
                    for directory in sorted(directories, key=lambda item: item.as_posix()):
                        info = tarfile.TarInfo(directory.as_posix())
                        info.type = tarfile.DIRTYPE
                        info.mode = 0o755
                        info.mtime = epoch
                        archive.addfile(info)
                    for relative in sorted(members, key=lambda item: item.as_posix()):
                        info = tarfile.TarInfo(f"{ROOT}/{relative.as_posix()}")
                        info.size = len(members[relative])
                        info.mode = modes[relative]
                        info.mtime = epoch
                        info.uid = info.gid = 0
                        info.uname = info.gname = ""
                        archive.addfile(info, io.BytesIO(members[relative]))
        temp_archive.chmod(0o644)
        os.replace(temp_archive, archive_path)
    finally:
        temp_archive.unlink(missing_ok=True)

    checksum = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    checksum_path.write_text(f"{checksum}  {archive_name}\n", encoding="utf-8")
    metadata_path.write_bytes(metadata_bytes)
    return archive_path, checksum_path, metadata_path


def self_test() -> None:
    """Exercise packaging and exclusion rules in an isolated temporary tree."""
    with tempfile.TemporaryDirectory(prefix="dianda-release-test-") as temporary:
        base = Path(temporary)
        project = base / "fixture"
        output = base / "out"
        for source in SOURCE_FILES:
            target = project / source
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f"# fixture: {source}\n", encoding="utf-8")
        compose = project / "deploy/docker-compose.yml"
        compose.write_text(
            "services:\n"
            "  caddy:\n"
            "    volumes:\n"
            "      - ./Caddyfile:/etc/caddy/Caddyfile:ro\n"
            "      - ./frontend:/srv/frontend:ro\n"
            "  backend:\n"
            "    build:\n"
            "      context: ..\n"
            "      dockerfile: deploy/Dockerfile.backend\n"
            "      args:\n"
            "        PIP_INDEX_URL: ${PIP_INDEX_URL:-https://pypi.org/simple}\n",
            encoding="utf-8",
        )
        for relative in (APP_DIR / "main.py", DIST / "index.html", DIST / "assets/app.js"):
            target = project / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("safe fixture content\n", encoding="utf-8")
        for name in REQUIRED_SCRIPTS:
            target = project / "scripts" / "ecs" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("#!/bin/sh\n# fixture\n", encoding="utf-8")
            target.chmod(0o755)
        for relative in (
            ".env", "backend/.env", "deploy/.env.production", "node_modules/pkg/index.js",
            "backend/data/dianda.db", "frontend/dist/old.db", "backend/app/__pycache__/main.pyc",
            "backend/app/private_key.pem", "deploy/.env.example",
        ):
            target = project / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text("must not ship\n", encoding="utf-8")
        (project / "frontend" / "dist" / ".env").write_text("TOKEN=bad\n", encoding="utf-8")

        archive, checksums, metadata = build_release(project, output, "a" * 40, timestamp="2026-01-02T03:04:05Z")
        with tarfile.open(archive, "r:gz") as bundle:
            names = bundle.getnames()
            assert f"{ROOT}/frontend/index.html" in names
            assert f"{ROOT}/frontend/assets/app.js" in names
            assert f"{ROOT}/backend/app/main.py" in names
            assert f"{ROOT}/Caddyfile" in names
            assert f"{ROOT}/Dockerfile.backend" in names
            assert f"{ROOT}/docker-compose.yml" in names
            assert f"{ROOT}/scripts/ecs/install-agent.sh" in names
            assert not any("/deploy/" in name or "/dist/" in name for name in names)
            assert not any(".env" in name or "node_modules" in name or name.endswith((".db", ".pyc", ".pem")) for name in names)
            generated_compose = bundle.extractfile(f"{ROOT}/docker-compose.yml").read().decode("utf-8")
            validate_compose(generated_compose)
            assert "context: ." in generated_compose
            assert "dockerfile: Dockerfile.backend" in generated_compose
            release = json.load(bundle.extractfile(f"{ROOT}/release.json"))
            assert release["commit"] == "a" * 40
            assert release["build_time"] == "2026-01-02T03:04:05Z"
        expected = hashlib.sha256(archive.read_bytes()).hexdigest() + "  " + archive.name + "\n"
        assert checksums.read_text(encoding="utf-8") == expected
        assert json.loads(metadata.read_text(encoding="utf-8")) == release
        second, _, _ = build_release(project, output, "a" * 40, timestamp="2026-01-02T03:04:05Z")
        assert archive.read_bytes() == second.read_bytes(), "Build is not reproducible"

        # A recognized secret must fail before the archive is created.
        (project / APP_DIR / "main.py").write_text("sk-" + "A" * 24 + "\n", encoding="utf-8")
        try:
            build_release(project, base / "bad-out", "b" * 40)
        except ValueError as exc:
            assert "credential" in str(exc)
        else:
            raise AssertionError("Credential scan did not reject the fixture")
        print("Self-test passed: flat layout, exclusions, checksums, metadata, reproducibility, secret scan.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--output-dir", type=Path, default=Path("release"))
    parser.add_argument("--commit", help="Full or short Git SHA (defaults to local HEAD)")
    parser.add_argument("--version", default=VERSION)
    parser.add_argument("--self-test", action="store_true", help="Run isolated standard-library tests")
    args = parser.parse_args(argv)
    if args.self_test:
        self_test()
        return 0
    try:
        commit = (args.commit or git_commit(args.project_root)).lower()
        archive, checksums, _ = build_release(args.project_root, args.output_dir, commit, args.version)
    except (OSError, ValueError) as exc:
        print(f"Package release failed: {exc}", file=sys.stderr)
        return 1
    print(f"Archive: {archive}")
    print(f"Checksums: {checksums}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
