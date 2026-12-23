#!/bin/bash
# Build the wrapper and the flasher for this machine's architecture into ../bin.
# The 32-bit pair must be built on Raspbian (ARMv6): Debian's armhf cross
# compiler links ARMv7 startup code, which crashes on a Pi Zero / Zero W / 1.
# Build on the oldest release to support (bullseye): the binary needs its glibc or newer.
set -euo pipefail
cd "$(dirname "$0")"
bits=$(getconf LONG_BIT)
if [ "$bits" = 32 ] && ! echo | gcc -dM -E - | grep -q '__ARM_ARCH 6'; then
	echo "32-bit binaries need an ARMv6 compiler (Raspbian)" >&2
	exit 1
fi
gcc -O2 -Wall -DFULL_PATH=\"/usr/bin/pijuice_cli.py\" -o "../bin/pijuice_cli$bits" setuid-prog.c
if [ "${1:-}" != wrapper ]; then
	gcc -Wall -o "../bin/pijuiceboot$bits" ../../../Firmware/pijuiceboot.c
fi
