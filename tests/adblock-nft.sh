#!/bin/sh
# Проверяем встроенный модуль без установки панели и доступа к файрволу.
set -e
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
sed -n '/^AB_IP_NFT=/p; /^_ab_ip_table() {$/,/^}/p' ZapretManager_LuCI.sh > "$tmp/backend"
awk '/^cat .*_zmi_st\/mod\/adblock.sh.*ZM_INSTALLER_EOF/ { mod=1; next }
     mod && /^ZM_INSTALLER_EOF$/ { exit }
     mod { print }' ZapretManager_LuCI.sh > "$tmp/adblock"
export JOBS_DIR=$tmp AB_IP_DIR=$tmp
echo sample > "$tmp/sample.txt"
echo "sample 1" > "$tmp/adblock.ip.sig"
echo 1 > "$tmp/adblock.ip.cnt"
echo '17 4' > "$tmp/adblock.ip.hits0"
nft() {
    echo "$*" >> "$tmp/calls"
    case "$*" in
        '-t --version') [ "$mode" != legacy ]; return ;;
        'list chain inet zm_adblock_ip '*) echo 'counter packets 3 bytes 100 drop'; return ;;
    esac
    if [ "$1" = -t ]; then
        [ "$mode" != legacy ] || return 1
        shift
    fi
    [ "$mode" != missing ] || return 1
    case "$*" in
        'list table inet zm_adblock_ip') return 0 ;;
        '-a list table inet zm_adblock_ip') echo 'table inet zm_adblock_ip { # handle 17' ;;
        *) return 1 ;;
    esac
}
for mode in upgrading modern legacy missing; do (
    # Уже запущенный backend может загрузить новый модуль во время обновления.
    if [ "$mode" = upgrading ]; then export AB_IP_NFT=zm_adblock_ip; else . "$tmp/backend"; fi
    . "$tmp/adblock"
    _ab_tch_ip() { echo sample; }
    _ab_on() { return 0; }
    _ab_ip_load() { loaded=yes; }
    loaded=no
    : > "$tmp/calls"
    _ab_ip_sync normal
    if [ "$mode" = missing ]; then
        [ "$loaded" = yes ]
        [ "$(_ab_ip_json)" = '{"live":false,"n":0,"hits":0}' ]
        if grep -q '^list table' "$tmp/calls"; then exit 1; fi
    else
        [ "$loaded" = no ] || { echo "$mode: unexpected reload" >&2; exit 1; }
        if [ "$mode" = modern ]; then [ "$(cat "$tmp/calls")" = '-t list table inet zm_adblock_ip' ]; fi
        [ "$(_ab_ip_json)" = '{"live":true,"n":1,"hits":5}' ]
    fi
    echo "OK: $mode"
); done
