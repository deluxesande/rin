# Connect the test phone over Wi-Fi and point its debug build here. Usage: just device [phone-ip]
device ip="":
    #!/usr/bin/env bash
    set -euo pipefail
    adb="${ANDROID_HOME:-$HOME/Android/Sdk}/platform-tools/adb"
    command -v adb >/dev/null 2>&1 && adb=adb
    ip="${1:-}"

    # Already connected over Wi-Fi.
    [[ -n $ip ]] || ip=$("$adb" devices | awk -F: '/:5555[[:space:]]+device/{print $1; exit}')

    # Plugged in over USB: switch adbd to TCP and read the phone's Wi-Fi address.
    if [[ -z $ip ]]; then
        usb=$("$adb" devices | awk '$2 == "device" && $1 !~ /:/ {print $1; exit}')
        [[ -n $usb ]] || { echo "no phone found: plug it in once, or run 'just device <phone-ip>'"; exit 1; }
        "$adb" tcpip 5555 >/dev/null
        sleep 2
        ip=$("$adb" -s "$usb" shell ip -4 addr show wlan0 | awk '/inet /{sub(/\/.*/, "", $2); print $2; exit}')
    fi
    [[ -n $ip ]] || { echo "could not read the phone's Wi-Fi address; pass it: just device <phone-ip>"; exit 1; }

    "$adb" connect "$ip:5555" >/dev/null
    "$adb" -s "$ip:5555" reverse tcp:8000 tcp:8000
    "$adb" -s "$ip:5555" reverse tcp:9000 tcp:9000
    echo "phone $ip:5555 -> 127.0.0.1:8000 (API) and 127.0.0.1:9000 (storage); cable unplugged is fine"
