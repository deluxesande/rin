# Connect the test phone over Wi-Fi and point its debug build here. Usage: just device [phone-ip]
device ip="":
    #!/usr/bin/env bash
    set -euo pipefail
    adb="${ANDROID_HOME:-$HOME/Android/Sdk}/platform-tools/adb"
    command -v adb >/dev/null 2>&1 && adb=adb
    target="${1:-}"

    # Already connected over Wi-Fi.
    [[ -n $target ]] || target=$("$adb" devices | awk -F'\t' '$2 == "device" && $1 ~ /:[0-9]+$/ {print $1; exit}')

    # Wireless debugging or a previous `adb tcpip` advertises itself over mDNS.
    if [[ -z $target ]]; then
        for candidate in $("$adb" mdns services 2>/dev/null | awk '$2 ~ /^_adb(-tls-connect)?\._tcp$/ {print $3}'); do
            if "$adb" connect "$candidate" >/dev/null 2>&1; then target=$candidate; break; fi
        done
    fi

    # Plugged in: switch adbd to TCP and read the phone's Wi-Fi address.
    if [[ -z $target ]]; then
        usb=$("$adb" devices | awk '$2 == "device" && $1 !~ /:/ {print $1; exit}')
        [[ -n $usb ]] || { echo "no phone found: plug it in once, or run 'just device <phone-ip>'"; exit 1; }
        "$adb" tcpip 5555 >/dev/null
        sleep 2
        host=$("$adb" -s "$usb" shell ip -4 addr show wlan0 | awk '/inet /{sub(/\/.*/, "", $2); print $2; exit}')
        target="$host:5555"
        "$adb" connect "$target" >/dev/null
    fi

    "$adb" -s "$target" reverse tcp:8000 tcp:8000
    "$adb" -s "$target" reverse tcp:9000 tcp:9000
    echo "phone $target -> 127.0.0.1:8000 (API) and 127.0.0.1:9000 (storage); cable unplugged is fine"
