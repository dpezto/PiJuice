# Viewfinder

Full-screen preview of a Pi camera (written for a Camera Module 3 NoIR on a Pi Zero W with a 480×800
portrait panel and a PiJuice), shown at boot and toggled by PiJuice SW3. On the console it runs
`cage` + GStreamer, so the GPU rotates the frames; under a desktop it falls back to `rpicam-hello`.

While the preview runs it watches the battery through the PiJuice driver's sysfs
(`/sys/class/power_supply/pijuice`, published by `pijuice-base`):

- ≤ 30 % or ≤ 3.60 V, discharging: LED D2 turns amber. Nothing on screen.
- ≤ 20 % or ≤ 3.50 V: a banner along the bottom edge, until the charger is in.
- On charge: LED off, banner gone.

cage has no layer-shell, so the banner is a second window: `vf-banner` puts the image on a transparent
full-screen surface, and cage blends it over the camera on the GPU (+3 % CPU in cage; drawing it into the
frames in GStreamer cost +40 %).

Voltage as well as charge because the gauge reads high near empty: the 3.4 V halt can come at ~17 %.
Thresholds, rotation and sizes are variables at the top of each block in `viewfinder`.

## Files

| File | Installed to |
|---|---|
| `viewfinder` | `/usr/local/bin/viewfinder` (owned by the user it runs as) |
| `viewfinder.service` | `/etc/systemd/system/`: the cage + GStreamer kiosk (`--kiosk`) |
| `viewfinder-autostart.service` | `/etc/systemd/system/`, enabled: starts it at boot (`--fg`) |
| `vf-banner.c` | `/usr/local/bin/vf-banner`, built by `install.sh` |
| `low-battery.pam` | `/usr/local/share/viewfinder/` (rendered from `low-battery.svg`) |

`./install.sh` on the Pi installs them. Then set SW3 → `USER_FUNC6` = `/usr/local/bin/viewfinder-toggle` and LED D2 → `USER_LED`.

Rebuild the image after editing the SVG. It is drawn as the viewer sees it and turned for the output,
which is rotated to landscape while the camera, and the viewer, stay portrait (`banner_x` in `viewfinder`):

```sh
rsvg-convert low-battery.svg | magick - -rotate 90 -depth 8 PAM:low-battery.pam
```

## Trying the alert

With the preview running, point a second alert loop at a fake sysfs directory (`echo Charging >$f/status` clears it):

```sh
f=$(mktemp -d); echo Discharging >$f/status; echo 19 >$f/capacity; echo 3700000 >$f/voltage_now
XDG_RUNTIME_DIR=/run/viewfinder WAYLAND_DISPLAY=wayland-0 VIEWFINDER_PS=$f VIEWFINDER_POLL=2 \
  /usr/local/bin/viewfinder --battery-alert
```
