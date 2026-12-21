#!/usr/bin/env bash
set +x
set -euo pipefail
model_credentials=(HOST_OPENAI_API_KEY SERVER_OPENAI_API_KEY HOST_FOUNDRY_ACCESS_TOKEN SERVER_FOUNDRY_ACCESS_TOKEN)
export -n OPENAI_API_KEY "${model_credentials[@]}"
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
root=$PWD
python="$root/mcp-server/.venv/Scripts/python.exe"

mode=demo
if [[ ${1:-} == dev ]]; then
    mode=dev
    shift
fi
usage='Uso: bash demo.sh [dev]'
case "${1:-}" in
    -h|--help)
        printf '%s\n' "$usage" \
            'Script del entorno de pruebas local (APP_PROFILE=local).' \
            'Con dev, el IDE controla el MCP Server.' \
            'Cada application-local.yaml elige su proveedor.' \
            'Los puertos del Host, Gateway y Server se leen de sus YAML.' \
            'La demo usa el par PEM de prueba que está en dev/fixtures.'
        exit 0
        ;;
esac
if (( $# > 0 )); then
    printf '%s\n' "$usage" >&2
    exit 2
fi

if [[ ${APP_PROFILE-local} != local ]]; then
    printf '%s\n' 'demo.sh solo admite APP_PROFILE=local. Para producción inicia mcp_server.server directamente.' >&2
    exit 2
fi

for service in mocks mcp-server mcp-gateway mcp-host; do
    if [[ ! -f "$service/.venv/Scripts/python.exe" ]]; then
        printf 'Prepara %s con uv sync --locked --project %s\n' "$service" "$service" >&2
        exit 1
    fi
done

ide_args=()
if [[ $mode == dev ]]; then
    state=$(mktemp -d -t mcp-demo.XXXXXXXX)
    ide_config=$(cygpath -am "$state/server.json")
    ide_args=(--ide "$ide_config")
fi
declare -A pids hosts ports urls
cleanup() {
    local pid windows_pid
    for pid in "${pids[@]}"; do
        if read -r windows_pid 2>/dev/null < "/proc/$pid/winpid"; then
            MSYS2_ARG_CONV_EXCL='*' taskkill.exe /PID "$windows_pid" /T /F >/dev/null 2>&1 || true
        fi
        wait "$pid" 2>/dev/null || true
    done
    if [[ $mode == dev ]]; then
        rm -f -- "$ide_config"
        rmdir -- "$state"
    fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

coproc PREPARE { "$python" -m dev.demo_config "${ide_args[@]}"; }
prepare_pid=$!
{
    while IFS= read -r -d '' variable && [[ -n $variable ]]; do
        [[ " ${model_credentials[*]} " == *" $variable "* ]] || exit 1
        value=${!variable-}
        printf '%s\n' "${value//[[:space:]]/ }"
    done
    mapfile -d '' -t config
} <&"${PREPARE[0]}" >&"${PREPARE[1]}"
unset value
wait "$prepare_pid"

start_service() (
    local name=$1 module=$2 variable
    shift 2
    while IFS= read -r variable; do
        export -n "$variable"
    done < <(compgen -e)
    export "$@"
    cd -- "$root/$name"
    exec "$root/$name/.venv/Scripts/python.exe" -m "$module" </dev/null
)

index=0
while (( index < ${#config[@]} )); do
    service=${config[index]}
    hosts[$service]=${config[index+1]}
    ports[$service]=${config[index+2]}
    urls[$service]=${config[index+3]}
    index=$((index + 4))
    variables=()
    while [[ -n ${config[index]} ]]; do
        variables+=("${config[index]}")
        index=$((index + 1))
    done
    index=$((index + 1))
    if [[ $mode == dev && $service == mcp-server ]]; then
        continue
    fi
    case "$service" in
        mocks) module=main ;;
        mcp-server) module=mcp_server.server ;;
        mcp-gateway) module=mcp_gateway.main ;;
        mcp-host) module=mcp_host.main ;;
    esac
    start_service "$service" "$module" "${variables[@]}" &
    pids[$service]=$!
done
unset config variables

check_services() {
    local service
    for service in "${!pids[@]}"; do
        if ! kill -0 "${pids[$service]}" 2>/dev/null; then
            printf '%s se detuvo.\n' "$service" >&2
            exit 1
        fi
    done
}

deadline=$((SECONDS + 45))
for service in "${!pids[@]}"; do
    until (: <> "/dev/tcp/${hosts[$service]}/${ports[$service]}") 2>/dev/null; do
        check_services
        if (( SECONDS >= deadline )); then
            printf '%s no inició en el puerto %s.\n' "$service" "${ports[$service]}" >&2
            exit 1
        fi
        sleep 0.15
    done
done
check_services

printf 'CAS: %s\n' "${urls[mocks]}"
printf 'Server: %s\n' "${urls[mcp-server]}"
printf 'Gateway: %s\n' "${urls[mcp-gateway]}"
printf 'Chat: %s\n' "${urls[mcp-host]}"
if [[ $mode == dev ]]; then
    printf 'IDE: %s\n' "$ide_config"
    printf '%s\n' 'Entorno listo. Inicia el módulo dev.server desde el IDE con esa ruta.'
else
    printf '%s\n' 'Demo lista.'
fi
printf '%s\n' 'Pulsa Intro o Ctrl+C para cerrar.'

while true; do
    if IFS= read -r -t 0.25; then
        break
    elif (( $? == 1 )); then
        break
    fi
    check_services
done
