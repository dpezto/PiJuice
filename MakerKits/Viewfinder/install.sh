#!/bin/sh
# Install the viewfinder on the Pi, from this directory, as the user it runs as
# (the units say User=dpezto; edit them first for another user). Needs sudo.
set -e
cd "$(dirname "$0")"
sudo apt-get install -y cage wlr-randr gstreamer1.0-tools gstreamer1.0-libcamera \
  gstreamer1.0-plugins-base gcc libwayland-dev wayland-protocols pkg-config
# vf-banner, the low-battery banner window.
b=$(mktemp -d)
x=/usr/share/wayland-protocols/stable/xdg-shell/xdg-shell.xml
wayland-scanner client-header $x "$b/xdg-shell-client-protocol.h"
wayland-scanner private-code $x "$b/xdg-shell-protocol.c"
cc -O2 -Wall -I"$b" -o "$b/vf-banner" vf-banner.c "$b/xdg-shell-protocol.c" $(pkg-config --cflags --libs wayland-client)
sudo install -m 755 "$b/vf-banner" /usr/local/bin/vf-banner
rm -r "$b"
# Owned by the user, in a directory the pijuice user can reach (SW3 runs it as the owner).
sudo install -m 755 -o "$(id -un)" -g "$(id -gn)" viewfinder /usr/local/bin/viewfinder
sudo install -m 755 viewfinder-led viewfinder-darkroom viewfinder-snap /usr/local/bin/
# Owned by pijuice: pijuice_sys.py runs it directly, without sudo (the fast SW3 path).
sudo install -m 755 -o pijuice -g pijuice viewfinder-toggle /usr/local/bin/viewfinder-toggle
sudo install -D -m 644 low-battery.pam /usr/local/share/viewfinder/low-battery.pam
sudo install -m 644 viewfinder.service viewfinder-autostart.service viewfinder-led.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable viewfinder-autostart.service viewfinder-led.service
echo "Set PiJuice buttons (pijuice_cli > User Scripts):"
echo "  SW3 single -> USER_FUNC6 = /usr/local/bin/viewfinder-toggle"
echo "  SW2 single -> USER_FUNC2 = /usr/local/bin/viewfinder-snap"
echo "  SW2 double -> USER_FUNC1 = /usr/local/bin/viewfinder-darkroom"
echo "  LED D1 -> CHARGE_STATUS (10,20,15), LED D2 -> USER_LED"
