#!/bin/bash
# GCP has no public Kali image. The kali server boots Debian 12 and this startup script
# turns it into Kali Rolling with the headless tool set, the way Kali documents converting
# a Debian install. GCP runs startup-script on every boot; the marker keeps this to the first.
set -euo pipefail

MARKER=/var/lib/attack-range/kali-bootstrap.done
[ -f "$MARKER" ] && exit 0

export DEBIAN_FRONTEND=noninteractive
APT_OPTIONS=(-y -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)

curl -fsSL https://archive.kali.org/archive-keyring.gpg -o /usr/share/keyrings/kali-archive-keyring.gpg
# Keep the Google Cloud repositories for the guest agent; replace the Debian ones with Kali.
rm -f /etc/apt/sources.list.d/debian.sources
echo "deb [signed-by=/usr/share/keyrings/kali-archive-keyring.gpg] http://http.kali.org/kali kali-rolling main contrib non-free non-free-firmware" \
  > /etc/apt/sources.list
apt-get update
apt-get "${APT_OPTIONS[@]}" full-upgrade
apt-get "${APT_OPTIONS[@]}" install kali-linux-headless
apt-get "${APT_OPTIONS[@]}" autoremove

mkdir -p "$(dirname "$MARKER")"
touch "$MARKER"
