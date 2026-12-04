#!/usr/bin/env bash
# Deploy the latest verified GitHub release. Never print or package .env contents.
set -euo pipefail
umask 077

DEPLOY_ROOT=/opt/dianda
readonly RELEASES_DIR="${DEPLOY_ROOT}/releases"
readonly CURRENT_LINK="${DEPLOY_ROOT}/current"
readonly BACKUP_DIR="${DEPLOY_ROOT}/backups/database"
readonly LOG_FILE="${DEPLOY_ROOT}/deploy.log"
readonly RELEASE_ARCHIVE=dianda-release.tar.gz
readonly RELEASE_CHECKSUMS=SHA256SUMS
readonly DATA_VOLUME=dianda_backend_data
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
readonly SCRIPT_DIR
readonly BACKUP_SCRIPT="${SCRIPT_DIR}/backup_sqlite.py"
readonly REPO="${GITHUB_REPO:-yigenfeng0707-netizen/dianda-store-agent}"
readonly COMPOSE_PROJECT_NAME=dianda
export COMPOSE_PROJECT_NAME

# Timestamped logs may contain service URLs, but never environment values.
log() {
    printf '[%s] %s\n' "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" "$*"
}

die() {
    log "ERROR: $*"
    exit 1
}

trap 'status=$?; if (( status != 0 )); then log "Deployment failed (exit ${status}); current symlink is left unchanged until rollback."; fi' EXIT

mkdir -p -- "${DEPLOY_ROOT}" "${RELEASES_DIR}" "${BACKUP_DIR}"
touch -- "${LOG_FILE}"
chmod 600 -- "${LOG_FILE}"
exec >>"${LOG_FILE}" 2>&1

log "Starting deployment from ${REPO}."
readonly DEPLOY_ROOT

[[ "${REPO}" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || die "Invalid GITHUB_REPO."
[[ -f "${BACKUP_SCRIPT}" ]] || die "Missing backup script: ${BACKUP_SCRIPT}"
for command in curl jq tar sha256sum mktemp flock docker python3; do
    command -v "${command}" >/dev/null 2>&1 || die "Required command not found: ${command}"
done
docker compose version >/dev/null 2>&1 || die "Docker Compose is unavailable."
docker info >/dev/null 2>&1 || die "Cannot access the Docker daemon."

# systemd already holds this lock; direct/manual runs get the same protection.
if [[ "${DIANDA_SYSTEMD_LOCK:-0}" != "1" ]]; then
    exec 9>"${DEPLOY_ROOT}/.deploy.lock"
    flock -n 9 || die "Another deployment is already running."
fi
DOWNLOAD_DIR="$(mktemp -d "${DEPLOY_ROOT}/.download.XXXXXXXX")"
readonly DOWNLOAD_DIR
EXTRACT_DIR="$(mktemp -d "${DEPLOY_ROOT}/.extract.XXXXXXXX")"
readonly EXTRACT_DIR
cleanup() {
    rm -rf -- "${DOWNLOAD_DIR}" "${EXTRACT_DIR}"
}
trap 'status=$?; cleanup; if (( status != 0 )); then log "Deployment failed (exit ${status})."; fi' EXIT

readonly API_URL="https://api.github.com/repos/${REPO}/releases/latest"
curl --fail --silent --show-error --location --retry 5 \
    --connect-timeout 10 --max-time 60 \
    "${API_URL}" --output "${DOWNLOAD_DIR}/release.json"

jq -e '
    type == "object" and
    (.tag_name | type == "string" and length > 0) and
    (.assets | type == "array") and
    (any(.assets[]?;
        .name == "dianda-release.tar.gz" and
        (.browser_download_url | type == "string") and
        (.browser_download_url | startswith("https://github.com/"))
    )) and
    (any(.assets[]?;
        .name == "SHA256SUMS" and
        (.browser_download_url | type == "string") and
        (.browser_download_url | startswith("https://github.com/"))
    ))
' "${DOWNLOAD_DIR}/release.json" >/dev/null || die "Latest release lacks the required public assets."

archive_url="$(jq -r '.assets[] | select(.name == "dianda-release.tar.gz") | .browser_download_url' "${DOWNLOAD_DIR}/release.json")"
checksums_url="$(jq -r '.assets[] | select(.name == "SHA256SUMS") | .browser_download_url' "${DOWNLOAD_DIR}/release.json")"
[[ "$(jq '[.assets[] | select(.name == "dianda-release.tar.gz")] | length' "${DOWNLOAD_DIR}/release.json")" -eq 1 ]] \
    || die "Release contains duplicate archive assets."
[[ "$(jq '[.assets[] | select(.name == "SHA256SUMS")] | length' "${DOWNLOAD_DIR}/release.json")" -eq 1 ]] \
    || die "Release contains duplicate checksum assets."

curl --fail --silent --show-error --location --retry 5 \
    --connect-timeout 10 --max-time 300 \
    "${archive_url}" --output "${DOWNLOAD_DIR}/${RELEASE_ARCHIVE}"
curl --fail --silent --show-error --location --retry 5 \
    --connect-timeout 10 --max-time 60 \
    "${checksums_url}" --output "${DOWNLOAD_DIR}/${RELEASE_CHECKSUMS}"

# A checksum manifest is public data: parse exactly one unadorned SHA-256 line.
[[ -f "${DOWNLOAD_DIR}/${RELEASE_CHECKSUMS}" && ! -L "${DOWNLOAD_DIR}/${RELEASE_CHECKSUMS}" ]] \
    || die "Invalid checksum file."
checksum_lines=()
while IFS= read -r line; do
    checksum_lines+=("${line}")
done < <(jq -Rsr \
    'split("\n") | map(select(length > 0)) | select(length == 1) | .[0] |
     capture("^(?<hash>[0-9A-Fa-f]{64})[ \\t]+\\*?(?<name>dianda-release\\.tar\\.gz)$") |
     "\(.hash)  \(.name)"' \
    "${DOWNLOAD_DIR}/${RELEASE_CHECKSUMS}") || die "Malformed SHA256SUMS; expected one dianda-release.tar.gz entry."
[[ "${#checksum_lines[@]}" -eq 1 ]] || die "SHA256SUMS must contain exactly one archive entry."
printf '%s\n' "${checksum_lines[0]}" >"${DOWNLOAD_DIR}/verified.sha256"
(
    cd -- "${DOWNLOAD_DIR}"
    sha256sum --check --status verified.sha256
) || die "Release SHA-256 verification failed."

log "Archive checksum verified; validating paths."

# tarfile inspects member types directly. Reject links, devices, duplicates,
# absolute paths and traversal before any member is written to disk.
python3 -I - "${DOWNLOAD_DIR}/${RELEASE_ARCHIVE}" <<'PY'
import sys
import tarfile
from pathlib import PurePosixPath

entries = set()
required = {
    "dianda-release/docker-compose.yml",
    "dianda-release/Caddyfile",
    "dianda-release/Dockerfile.backend",
    "dianda-release/backend",
    "dianda-release/frontend",
    "dianda-release/scripts",
    "dianda-release/release.json",
}
with tarfile.open(sys.argv[1], mode="r:gz") as archive:
    for member in archive.getmembers():
        name = member.name
        if not member.isfile() and not member.isdir():
            raise SystemExit(f"Archive member is not a regular file/directory: {name!r}")
        if name == "." and member.isdir():
            continue
        if not name or name.startswith("/") or "\\" in name:
            raise SystemExit(f"Unsafe archive path: {name!r}")
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts:
            raise SystemExit(f"Unsafe archive path: {name!r}")
        if not path.parts or path.parts[0] != "dianda-release":
            raise SystemExit(f"Archive member is outside dianda-release/: {name!r}")
        normalized = str(path)
        if any(part in {".env", "dianda.db"} for part in path.parts):
            raise SystemExit(f"Secrets/database are forbidden in the release: {name!r}")
        if normalized in entries:
            raise SystemExit(f"Duplicate archive member: {name!r}")
        entries.add(normalized)

missing = sorted(required.difference(entries))
if missing:
    raise SystemExit("Archive is missing required paths: " + ", ".join(missing))
PY

tar --extract --file "${DOWNLOAD_DIR}/${RELEASE_ARCHIVE}" \
    --directory "${EXTRACT_DIR}" --no-same-owner --no-same-permissions \
    || die "Release extraction failed."

readonly SOURCE_DIR="${EXTRACT_DIR}/dianda-release"
[[ -d "${SOURCE_DIR}" && ! -L "${SOURCE_DIR}" ]] || die "Invalid release root."
[[ -f "${SOURCE_DIR}/docker-compose.yml" && ! -L "${SOURCE_DIR}/docker-compose.yml" ]] \
    || die "Release has no docker-compose.yml."
[[ -f "${SOURCE_DIR}/Caddyfile" && ! -L "${SOURCE_DIR}/Caddyfile" ]] \
    || die "Release has no Caddyfile."
[[ -f "${SOURCE_DIR}/Dockerfile.backend" && ! -L "${SOURCE_DIR}/Dockerfile.backend" ]] \
    || die "Release has no Dockerfile.backend."
[[ -f "${SOURCE_DIR}/release.json" && ! -L "${SOURCE_DIR}/release.json" ]] \
    || die "Release has no release.json."
jq -e 'type == "object"' "${SOURCE_DIR}/release.json" >/dev/null \
    || die "release.json is not a JSON object."

# Fail on any symlink introduced after listing (defense in depth).
if find "${SOURCE_DIR}" -type l -print -quit | grep -q .; then
    die "Release contains a symbolic link."
fi

archive_sha="$(sha256sum "${DOWNLOAD_DIR}/${RELEASE_ARCHIVE}" | cut -d ' ' -f 1)"
readonly RELEASE_ID="${archive_sha}"
readonly RELEASE_DIR="${RELEASES_DIR}/${RELEASE_ID}"
[[ "${RELEASE_ID}" =~ ^[0-9a-f]{64}$ ]] || die "Invalid release identifier."
if [[ -e "${RELEASE_DIR}" || -L "${RELEASE_DIR}" ]]; then
    [[ -d "${RELEASE_DIR}" && ! -L "${RELEASE_DIR}" ]] || die "Release directory is an unexpected symlink."
    for required_file in release.json docker-compose.yml Caddyfile Dockerfile.backend; do
        [[ -f "${RELEASE_DIR}/${required_file}" ]] || die "Existing release is incomplete: ${required_file}"
    done
    log "Release ${RELEASE_ID} already exists; reusing the immutable directory."
else
    log "Installing release ${RELEASE_ID} into a new immutable directory."
    mkdir -p -- "${RELEASE_DIR}"
    chmod 700 -- "${RELEASE_DIR}"
    # GNU cp -a SOURCE/. copies contents (including dotfiles) on the target host.
    cp -a -- "${SOURCE_DIR}/." "${RELEASE_DIR}/"
fi

# The archive itself must be rootless; its root remains a directory.
chmod -R u=rwX,go=rX -- "${SOURCE_DIR}"
find "${SOURCE_DIR}" -type d -exec chmod 700 {} +
find "${SOURCE_DIR}" -type f -exec chmod 600 {} +

# Never overwrite an unknown root .env. Installer creates it only when absent.
# Compose interpolation requires these values, so inherit .env before config.
[[ ! -L "${DEPLOY_ROOT}/.env" ]] || die "Root .env must not be a symbolic link."
[[ -e "${DEPLOY_ROOT}/.env" ]] \
    || die "Missing root .env; run install-agent.sh with SITE_DOMAIN, ACME_EMAIL and DIANDA_ADMIN_TOKEN."
chmod 600 -- "${DEPLOY_ROOT}/.env"
install -m 600 -- "${DEPLOY_ROOT}/.env" "${SOURCE_DIR}/.env"

site_domain="$(sed -n 's/^[[:space:]]*SITE_DOMAIN[[:space:]]*=[[:space:]]*//p' "${DEPLOY_ROOT}/.env" | tail -n 1)"
site_domain="${site_domain%$'\r'}"
site_domain="${site_domain%\"}"
site_domain="${site_domain#\"}"
site_domain="${site_domain%\'}"
site_domain="${site_domain#\'}"
[[ "${site_domain}" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]] \
    || die "Root .env has no valid SITE_DOMAIN."

compose_cmd=(docker compose --project-directory "${SOURCE_DIR}" -f "${SOURCE_DIR}/docker-compose.yml")
if ! "${compose_cmd[@]}" config --quiet; then
    die "Invalid Compose configuration; current deployment was not changed."
fi

previous_target=""
if [[ -e "${CURRENT_LINK}" || -L "${CURRENT_LINK}" ]]; then
    [[ -L "${CURRENT_LINK}" ]] || die "current exists but is not a symbolic link."
    previous_target="$(readlink -f -- "${CURRENT_LINK}")"
    [[ -n "${previous_target}" && -d "${previous_target}" ]] || die "current points to an invalid directory."
    [[ "${previous_target}" == "${RELEASES_DIR}/"* ]] || die "current points outside the releases directory."
fi

find "${RELEASE_DIR}" -type d -exec chmod 700 {} +
find "${RELEASE_DIR}" -type f -exec chmod 600 {} +
install -m 600 -- "${DEPLOY_ROOT}/.env" "${RELEASE_DIR}/.env"
# ROOT is overwritten; this is the immutable content-addressed release marker.
printf '%s\n' "${RELEASE_ID}" >"${RELEASE_DIR}/.release-sha"
chmod 600 -- "${RELEASE_DIR}/.release-sha"
ln -sfn -- "${RELEASE_DIR}" "${SOURCE_DIR}/.release-sha"

# Verify the final tree once more after copying, including inherited .env.
if find "${RELEASE_DIR}" -type l ! -name .release-sha -print -quit | grep -q .; then
    die "Final release contains an unexpected symbolic link."
fi

# Back up the live volume before switching current or touching containers.
# A first-ever installation has no volume yet and must not fail for that reason.
if docker volume inspect "${DATA_VOLUME}" >/dev/null 2>&1; then
    if [[ -n "${previous_target}" && -f "${previous_target}/docker-compose.yml" ]]; then
        python3 -I "${BACKUP_SCRIPT}" --release-dir "${previous_target}" --keep 10
    else
        python3 -I "${BACKUP_SCRIPT}" --release-dir "${SOURCE_DIR}" --keep 10
    fi
else
    log "Database volume ${DATA_VOLUME} does not exist; first deployment skips backup."
fi

readonly CURRENT_TMP="${DEPLOY_ROOT}/.current.$$"
ln -s -- "${RELEASE_DIR}" "${CURRENT_TMP}"
mv -Tf -- "${CURRENT_TMP}" "${CURRENT_LINK}"
log "current now points to release ${RELEASE_ID}."

cd -- "${RELEASE_DIR}"

rollback() {
    local status=$?
    trap - EXIT
    set +e
    log "Health/deployment failure; running docker compose down."
    local down_status=0
    docker compose down || down_status=$?
    if [[ -n "${previous_target}" && -d "${previous_target}" ]]; then
        ln -sfn -- "${previous_target}" "${CURRENT_LINK}"
        log "Restored previous symlink; rebuilding previous release."
        cd -- "${previous_target}" || return 1
        docker compose up -d --build
        local up_status=$?
        if (( up_status == 0 )); then
            health_check
            up_status=$?
        fi
        if (( up_status == 0 )); then
            log "Rollback completed successfully."
        else
            log "ERROR: Rollback did not pass health checks (down=${down_status}, up=${up_status})."
        fi
    else
        log "ERROR: No previous release exists; the new release was stopped."
    fi
    exit "${status}"
}

health_check() {
    local attempt backend_status caddy_status
    for (( attempt = 1; attempt <= 30; attempt++ )); do
        # Ask the backend directly. A Caddy HTTPS redirect is not a backend
        # health result; this must execute inside the backend container.
        backend_status=1
        if docker compose exec -T backend python -c \
            'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8000/api/health", timeout=3).read()' \
            >/dev/null 2>&1; then
            backend_status=0
        fi
        # Caddy must be running and serving, not crash-looping on a port bind.
        caddy_status=1
        local caddy_health
        if [[ "$(docker compose ps --status running --services caddy 2>/dev/null)" == "caddy" ]] \
            && caddy_health="$(docker compose exec -T caddy wget -qO- \
                --header="Host: ${site_domain}" "http://127.0.0.1/api/health" 2>/dev/null)" \
            && grep -q '"service":"dianda-backend"' <<<"${caddy_health}"; then
            caddy_status=0
        fi
        if (( backend_status == 0 && caddy_status == 0 )); then
            return 0
        fi
        if (( attempt < 30 )); then
            sleep 2
        fi
    done
    log "Health check failed (backend=${backend_status}, caddy=${caddy_status})."
    return 1
}

trap rollback ERR
log "Building and starting release ${RELEASE_ID}."
docker compose up -d --build
health_check
trap - ERR

log "Deployment ${RELEASE_ID} completed successfully."
