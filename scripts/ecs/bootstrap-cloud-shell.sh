#!/usr/bin/env bash
# One-command ECS bootstrap for Cloud Shell. Run as root; never prints secrets.
set -euo pipefail
umask 077

[[ "$(id -u)" -eq 0 ]] || { printf 'Run with sudo -E bash.\n' >&2; exit 1; }
: "${GITHUB_REPO:=yigenfeng0707-netizen/dianda-store-agent}"
: "${SITE_DOMAIN:=dianda.opcopcos.cn}"
[[ "${GITHUB_REPO}" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || { printf 'Invalid GITHUB_REPO.\n' >&2; exit 1; }
[[ "${SITE_DOMAIN}" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] || { printf 'Invalid SITE_DOMAIN.\n' >&2; exit 1; }
# Cloud Shell's temporary VM is not the ECS host. Refuse to install there.
: "${ECS_PRIVATE_IP:=172.29.135.71}"
actual_ip="$(curl -fsS --connect-timeout 2 --max-time 5 \
    http://100.100.100.200/latest/meta-data/private-ipv4 2>/dev/null || true)"
[[ "${actual_ip}" == "${ECS_PRIVATE_IP}" ]] || {
    printf 'Refusing bootstrap: expected ECS private IP %s, got %s. Use the ECS remote terminal, not standalone Cloud Shell.\n' \
        "${ECS_PRIVATE_IP}" "${actual_ip:-unknown}" >&2
    exit 1
}
for command in curl jq tar sha256sum openssl; do
    command -v "${command}" >/dev/null 2>&1 || { printf 'Missing command: %s\n' "${command}" >&2; exit 1; }
done

work="$(mktemp -d)"
trap 'rm -rf -- "${work}"' EXIT
readonly API_URL="https://api.github.com/repos/${GITHUB_REPO}/releases/latest"
curl -fsSL --retry 3 --connect-timeout 10 --max-time 60 "${API_URL}" -o "${work}/release.json"
archive_url="$(jq -er '.assets[] | select(.name == "dianda-release.tar.gz") | .browser_download_url' "${work}/release.json")"
checksums_url="$(jq -er '.assets[] | select(.name == "SHA256SUMS") | .browser_download_url' "${work}/release.json")"
[[ "$(jq '[.assets[] | select(.name == "dianda-release.tar.gz")] | length' "${work}/release.json")" -eq 1 ]]
curl -fsSL --retry 3 --connect-timeout 10 --max-time 300 "${archive_url}" -o "${work}/dianda-release.tar.gz"
curl -fsSL --retry 3 --connect-timeout 10 --max-time 60 "${checksums_url}" -o "${work}/SHA256SUMS"
(
    cd -- "${work}"
    awk 'NF != 2 || $2 != "dianda-release.tar.gz" || length($1) != 64 || $1 !~ /^[0-9a-fA-F]+$/ { exit 1 }' SHA256SUMS
    sha256sum --check --status SHA256SUMS
)
mkdir "${work}/unpacked"
tar -xzf "${work}/dianda-release.tar.gz" -C "${work}/unpacked" --no-same-owner --no-same-permissions
source_dir="${work}/unpacked/dianda-release"
[[ -d "${source_dir}" && ! -L "${source_dir}" ]]
python3 -I - "${work}/dianda-release.tar.gz" <<'PY'
import sys
import tarfile
from pathlib import PurePosixPath

with tarfile.open(sys.argv[1], "r:gz") as archive:
    names = set()
    for member in archive.getmembers():
        if not member.isfile() and not member.isdir():
            raise SystemExit("Non-regular archive member")
        path = PurePosixPath(member.name)
        if member.name == "." and member.isdir():
            continue
        if path.is_absolute() or ".." in path.parts or not path.parts or path.parts[0] != "dianda-release":
            raise SystemExit(f"Unsafe archive path: {member.name!r}")
        if member.name in names or any(part in {".env", "dianda.db"} for part in path.parts):
            raise SystemExit("Duplicate or forbidden archive member")
        names.add(member.name)
    required = {
        "dianda-release/docker-compose.yml", "dianda-release/Caddyfile",
        "dianda-release/Dockerfile.backend", "dianda-release/release.json",
        "dianda-release/scripts/ecs/install-agent.sh",
        "dianda-release/scripts/ecs/deploy-agent.sh",
        "dianda-release/scripts/ecs/backup_sqlite.py",
    }
    if not required.issubset(names):
        raise SystemExit("Release is missing deployment files")
PY

export GITHUB_REPO SITE_DOMAIN
export DIANDA_ADMIN_TOKEN="${DIANDA_ADMIN_TOKEN:-$(openssl rand -hex 32)}"
# The existing NPM/OpenResty edge owns public 443; Caddy listens locally on 8080.
export CADDY_HTTP_PORT="${CADDY_HTTP_PORT:-8080}"
unset CADDY_HTTPS_PORT
bash "${source_dir}/scripts/ecs/install-agent.sh"
printf 'Bootstrap complete. Configure the existing edge to proxy %s to http://127.0.0.1:%s.\n' \
    "${SITE_DOMAIN}" "${CADDY_HTTP_PORT}"
printf 'In the existing NPM edge, proxy %s to http://%s:%s (use the ECS private IP when NPM runs in Docker).\n' \
    "${SITE_DOMAIN}" "${ECS_PRIVATE_IP}" "${CADDY_HTTP_PORT}"
printf 'Then run: sudo systemctl start dianda-deploy.service\n'
