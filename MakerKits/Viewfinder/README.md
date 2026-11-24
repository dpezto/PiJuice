# Viewfinder

Full-screen preview of a Pi camera (written for a Camera Module 3 NoIR on a Pi Zero W with a 480×800
portrait panel and a PiJuice), shown at boot and toggled by PiJuice SW3. On the console it runs
`cage` + GStreamer, so the GPU rotates the frames; under a desktop it falls back to `rpicam-hello`.

While the preview runs it watches the battery through the PiJuice driver's sysfs
(`/sys/class/power_supply/pijuice`, published by `pijuice-base`):

- ≤ 20 % or ≤ 3.50 V, discharging: LED D2 turns dim amber and a banner shows along the bottom edge, until the charger is in.
- On charge: LED off, banner gone.

cage has no layer-shell, so the banner is a second window: `vf-banner` puts the image on a transparent
full-screen surface, and cage blends it over the camera on the GPU (+3 % CPU in cage; drawing it into the
frames in GStreamer cost +40 %).

Voltage as well as charge because the gauge reads high near empty: the 3.4 V halt can come at ~17 %.
Thresholds, rotation and sizes are variables at the top of each block in `viewfinder`.

## Buttons and LEDs (typhon)

| Hardware | Action / State | Script / Behavior |
|---|---|---|
| `SW1` | Single / double / 5 s | Power on / clean halt / forced power off |
| `SW3` | Single (`USER_FUNC6`) | `/usr/local/bin/viewfinder-toggle` (local screen on/off; yields any remote `rpicam-vid` stream) |
| `SW2` | Single (`USER_FUNC2`) | `/usr/local/bin/viewfinder-snap` (full-res still synced via `scp` to `/etc/viewfinder-sync.conf`, falls back to `~/snapshots/`) |
| `SW2` | Double (`USER_FUNC1`) | `/usr/local/bin/viewfinder-darkroom` (toggles darkroom: `D1`, `D2`, and onboard `ACT` LED off; also synced from `command-center`) |
| `SW2` | 3 s hold | `SYS_FUNC_REBOOT` |
| `D1` | `CHARGE_STATUS` (`10,20,15`) | Battery/charge status (off in darkroom) |
| `D2` | `USER_LED` (`viewfinder-led.service`) | Off when idle or in darkroom · brief green (~1.4 s) on saved photo · dim amber (`32,15,0`) on low battery · smooth breathing blue while remote `rpicam-vid` stream is active |

## Files

| File | Installed to |
|---|---|
| `viewfinder` | `/usr/local/bin/viewfinder` (owned by the user it runs as) |
| `viewfinder-toggle` | `/usr/local/bin/viewfinder-toggle` (owned by `pijuice`, fast SW3 FIFO path) |
| `viewfinder-snap` | `/usr/local/bin/viewfinder-snap` (SW2 single-press full-res snapshot + SSH sync) |
| `viewfinder-darkroom` | `/usr/local/bin/viewfinder-darkroom` (SW2 double-press & remote darkroom toggle) |
| `viewfinder-led` | `/usr/local/bin/viewfinder-led` (D2 LED status daemon & `snap` flash trigger) |
| `viewfinder.service` | `/etc/systemd/system/`: the cage + GStreamer kiosk (`--kiosk`) |
| `viewfinder-autostart.service` | `/etc/systemd/system/`, enabled: starts it at boot (`--fg`) |
| `viewfinder-led.service` | `/etc/systemd/system/`, enabled: D2 RGB LED daemon |
| `vf-banner.c` | `/usr/local/bin/vf-banner`, built by `install.sh` |
| `low-battery.pam` | `/usr/local/share/viewfinder/` (rendered from `low-battery.svg`) |

`./install.sh` on the Pi installs them. Configure the snapshot sync target in `/etc/viewfinder-sync.conf` (`SYNC_HOST`, `SYNC_DIR`).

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
