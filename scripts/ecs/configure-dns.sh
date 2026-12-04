#!/usr/bin/env bash
# Add the Dianda A record through an authenticated Alibaba Cloud CLI profile.
# The profile must already have DNS write permission; no credentials are stored here.
set -euo pipefail

: "${SITE_DOMAIN:=dianda.opcopcos.cn}"
: "${RECORD_VALUE:=47.98.35.86}"
[[ "${SITE_DOMAIN}" =~ ^[A-Za-z0-9-]+\.opcopcos\.cn$ ]] || { printf 'Unsupported SITE_DOMAIN.\n' >&2; exit 1; }
command -v aliyun >/dev/null 2>&1 || { printf 'Install aliyun-cli first.\n' >&2; exit 1; }
zone=opcopcos.cn
host="${SITE_DOMAIN%.${zone}}"

records="$(aliyun alidns DescribeDomainRecords --DomainName "${zone}" --RRKeyWord "${host}" --Type A --PageSize 100)"
count="$(jq -r '.TotalCount' <<<"${records}")"
[[ "${count}" =~ ^[0-9]+$ ]]
if (( count > 0 )); then
    record_id="$(jq -er --arg host "${host}" \
        '.DomainRecords.Record[] | select(.RR == $host) | .RecordId' <<<"${records}" | head -n 1)"
    [[ -n "${record_id}" ]] || { printf 'Matching A record was not found.\n' >&2; exit 1; }
    aliyun alidns UpdateDomainRecord --RecordId "${record_id}" \
        --RR "${host}" --Type A --Value "${RECORD_VALUE}" --TTL 600 >/dev/null
    printf 'Updated A record %s to %s.\n' "${SITE_DOMAIN}" "${RECORD_VALUE}"
else
    aliyun alidns AddDomainRecord --DomainName "${zone}" \
        --RR "${host}" --Type A --Value "${RECORD_VALUE}" --TTL 600 >/dev/null
    printf 'Added A record %s to %s.\n' "${SITE_DOMAIN}" "${RECORD_VALUE}"
fi
