#!/usr/bin/env bash
# Root-only installer. Existing .env contents are preserved verbatim.
set -euo pipefail
umask 077

readonly DEPLOY_ROOT=/opt/dianda
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
readonly SCRIPT_DIR
readonly DEPLOY_USER=deploy
readonly GITHUB_REPO="${GITHUB_REPO:-yigenfeng0707-netizen/dianda-store-agent}"
readonly SERVICE_FILE=/etc/systemd/system/dianda-deploy.service
readonly TIMER_FILE=/etc/systemd/system/dianda-deploy.timer

log() {
    printf '[install] %s\n' "$*"
}

die() {
    log "ERROR: $*" >&2
    exit 1
}

[[ "$(id -u)" -eq 0 ]] || die "Run this installer as root."
[[ "${GITHUB_REPO}" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] || die "Invalid GITHUB_REPO."
for command in install flock docker python3 systemctl useradd usermod getent; do
    command -v "${command}" >/dev/null 2>&1 || die "Required command not found: ${command}"
done
[[ -f "${SCRIPT_DIR}/deploy-agent.sh" ]] || die "Missing deploy-agent.sh beside installer."
[[ -f "${SCRIPT_DIR}/backup_sqlite.py" ]] || die "Missing backup_sqlite.py beside installer."

if ! id "${DEPLOY_USER}" >/dev/null 2>&1; then
    useradd --system --create-home --home-dir "/var/lib/${DEPLOY_USER}" \
        --shell /usr/sbin/nologin "${DEPLOY_USER}"
    log "Created system user ${DEPLOY_USER}."
fi
if getent group docker >/dev/null 2>&1; then
    usermod -a -G docker "${DEPLOY_USER}"
else
    log "WARNING: docker group is absent; add ${DEPLOY_USER} to the Docker access group."
fi

install -d -m 750 -o "${DEPLOY_USER}" -g "${DEPLOY_USER}" "${DEPLOY_ROOT}"
install -d -m 700 -o "${DEPLOY_USER}" -g "${DEPLOY_USER}" \
    "${DEPLOY_ROOT}/releases" "${DEPLOY_ROOT}/backups" "${DEPLOY_ROOT}/backups/database"
install -d -m 755 -o root -g root "${DEPLOY_ROOT}/scripts"
install -d -m 755 -o root -g root "${DEPLOY_ROOT}/scripts/ecs"
install -m 755 -o root -g root "${SCRIPT_DIR}/deploy-agent.sh" "${DEPLOY_ROOT}/scripts/ecs/deploy-agent.sh"
install -m 644 -o root -g root "${SCRIPT_DIR}/backup_sqlite.py" "${DEPLOY_ROOT}/scripts/ecs/backup_sqlite.py"
touch "${DEPLOY_ROOT}/deploy.log"
chown "${DEPLOY_USER}:${DEPLOY_USER}" "${DEPLOY_ROOT}/deploy.log"
chmod 600 "${DEPLOY_ROOT}/deploy.log"

# Refuse links and never overwrite an existing environment file, even an empty
# or unfamiliar one. Values are validated as single-line before being written.
[[ ! -L "${DEPLOY_ROOT}/.env" ]] || die "Root .env is a symbolic link."
if [[ ! -e "${DEPLOY_ROOT}/.env" ]]; then
    : "${SITE_DOMAIN:=}"
    : "${ACME_EMAIL:=}"
    : "${DIANDA_ADMIN_TOKEN:=}"
    for name in SITE_DOMAIN DIANDA_ADMIN_TOKEN; do
        value="${!name}"
        [[ -n "${value}" ]] || die "Missing ${name}; pass it in the installer environment."
        [[ "${value}" != *$'\n'* && "${value}" != *$'\r'* ]] || die "${name} must be a single line."
        [[ "${value}" != *"'"* ]] || die "${name} must not contain a single quote."
        if [[ "${name}" == SITE_DOMAIN && ! "${value}" =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$ ]]; then
            die "SITE_DOMAIN is not a valid hostname."
        fi
        if [[ "${name}" == DIANDA_ADMIN_TOKEN && ${#value} -lt 32 ]]; then
            die "DIANDA_ADMIN_TOKEN must contain at least 32 characters."
        fi
    done
    quote_env() {
        local value=$1
        printf "'%s'" "${value}"
    }
    (
        set -o noclobber
        {
            printf '# Managed by install-agent.sh; mode 600. Never commit this file.\n'
            printf 'SITE_DOMAIN=%s\n' "$(quote_env "${SITE_DOMAIN}")"
            if [[ -n "${ACME_EMAIL}" ]]; then
                printf 'ACME_EMAIL=%s\n' "$(quote_env "${ACME_EMAIL}")"
            fi
            printf 'DIANDA_ADMIN_TOKEN=%s\n' "$(quote_env "${DIANDA_ADMIN_TOKEN}")"
            printf 'DIANDA_FORCE_DEMO=1\nDIANDA_PUBLIC_DOCS=0\n'
            if [[ -n "${PIP_INDEX_URL:-}" ]]; then
                [[ "${PIP_INDEX_URL}" != *"'"* && "${PIP_INDEX_URL}" != *$'\n'* && "${PIP_INDEX_URL}" != *$'\r'* ]] \
                    || die "PIP_INDEX_URL must be a safe single-line URL."
                printf 'PIP_INDEX_URL=%s\n' "$(quote_env "${PIP_INDEX_URL}")"
            fi
            value="${CADDY_HTTP_PORT:-8080}"
            [[ "${value}" =~ ^[0-9]+$ ]] || die "CADDY_HTTP_PORT must be numeric."
            (( 10#${value} >= 1 && 10#${value} <= 65535 )) || die "CADDY_HTTP_PORT must be between 1 and 65535."
            printf 'CADDY_HTTP_PORT=%s\n' "${value}"
        } >"${DEPLOY_ROOT}/.env"
    ) || die "Could not create .env; it may already exist. Existing file was not overwritten."
    chown "${DEPLOY_USER}:${DEPLOY_USER}" "${DEPLOY_ROOT}/.env"
    log "Created root .env from installer environment."
else
    chown "${DEPLOY_USER}:${DEPLOY_USER}" "${DEPLOY_ROOT}/.env"
    log "Preserved existing root .env without reading or changing its contents."
fi
chmod 600 "${DEPLOY_ROOT}/.env"

install -m 644 -o root -g root /dev/stdin "${SERVICE_FILE}" <<EOF
[Unit]
Description=Deploy the latest Dianda GitHub release
After=network-online.target docker.service
Wants=network-online.target
Requires=docker.service

[Service]
Type=oneshot
User=${DEPLOY_USER}
Group=${DEPLOY_USER}
Environment=COMPOSE_PROJECT_NAME=dianda
Environment=DIANDA_SYSTEMD_LOCK=1
Environment=GITHUB_REPO=${GITHUB_REPO}
ExecStart=/usr/bin/flock -n ${DEPLOY_ROOT}/.deploy.lock ${DEPLOY_ROOT}/scripts/ecs/deploy-agent.sh
Nice=10
TimeoutStartSec=30min
EOF

install -m 644 -o root -g root /dev/stdin "${TIMER_FILE}" <<'EOF'
[Unit]
Description=Check for a Dianda release every five minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
Persistent=true
AccuracySec=1s
Unit=dianda-deploy.service

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now dianda-deploy.timer
log "Installed and enabled dianda-deploy.service and its five-minute timer."
log "Set SITE_DOMAIN, CADDY_HTTP_PORT and DIANDA_ADMIN_TOKEN in ${DEPLOY_ROOT}/.env (mode 600)."
log "Never paste DIANDA_ADMIN_TOKEN into logs, tickets or source control."
log "Manual deployment: sudo systemctl start dianda-deploy.service"
log "Deployment log: ${DEPLOY_ROOT}/deploy.log"
