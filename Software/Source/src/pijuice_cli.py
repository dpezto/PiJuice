#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""Entry point of ``pijuice_cli``; the setuid wrapper runs it as user pijuice.

The terminal menu lives in pijuice_tui, an importable and so byte-compiled module.
A script is recompiled on every start, and --status needs neither the menu nor
urwid, so this file stays small and imports the menu only to open it.
"""
import json
import sys

from pijuice_service import CONFIG_PATH_DEFAULT, PID_FILE_DEFAULT, PiJuiceService, low_energy_warnings, readable


def status_report(svc):
    """Battery/power snapshot for ``--status`` / ``--json`` (no TUI, no lock)."""
    report = svc.get_battery_report()
    report["io_voltage_mv"], report["io_current_ma"] = svc.get_io_voltage(), svc.get_io_current()
    report["warnings"] = low_energy_warnings(svc.config)
    return report


def status_text(report):
    status, policy = report.get("status") or {}, report.get("policy") or {}
    value = lambda key, fmt: fmt % report[key] if report.get(key) is not None else "?"
    battery = status.get("battery", "UNKNOWN")
    if battery == "NORMAL" and "PRESENT" in (status.get("powerInput"), status.get("powerInput5vIo")):
        state = "Not charging"  # e.g. paused at the charge limit; "On battery" would mislead
    else:
        state = readable(battery)
    lines = [
        "Battery: %s · %s · %s · %s" % (value("charge", "%s%%"), value("voltage", "%s mV"),
                                         state, value("temperature", "%s °C")),
        "Power input: %s · 5V GPIO: %s · load %s at %s" % (
            readable(status.get("powerInput", "UNKNOWN")), readable(status.get("powerInput5vIo", "UNKNOWN")),
            value("io_current_ma", "%s mA"), value("io_voltage_mv", "%s mV")),
        "Condition: %s" % report.get("condition", "?"),
        "Charge limit: " + ("on (pause %s%%, resume %s%%)" % (policy.get("limit"), policy.get("resume"))
                            if policy.get("enabled") else "off"),
        report.get("health", ""),
    ]
    return "\n".join(lines + ["! " + w for w in report.get("warnings", [])])


def _print_status(as_json):
    svc = PiJuiceService(config_path=CONFIG_PATH_DEFAULT, pid_file=PID_FILE_DEFAULT)
    try:
        report = status_report(svc)
    except Exception as exc:
        sys.stderr.write("pijuice_cli: cannot read the HAT: %s\n" % exc)
        return 1
    finally:
        svc.close()
    print(json.dumps(report, indent=2, default=str, ensure_ascii=False) if as_json else status_text(report))
    return 0


USAGE = """usage: pijuice_cli [--status | --json]

With no option, opens the interactive menu (needs a terminal: ssh -t host pijuice_cli).
  --status   print battery, power and battery-history status, then exit
  --json     the same as JSON, for scripts
"""


def main(args):
    if {"-h", "--help"} & set(args):
        print(USAGE, end="")
        return 0
    if {"--status", "--json"} & set(args):
        return _print_status("--json" in args)
    if args and args != ["--selftest"]:
        sys.stderr.write(USAGE)
        return 2
    if not args and not (sys.stdin.isatty() and sys.stdout.isatty()):
        # urwid would wait forever on a pipe (ssh host pijuice_cli)
        sys.stderr.write("pijuice_cli: no terminal. Use 'ssh -t' for the menu, or --status / --json.\n")
        return 2
    import pijuice_tui
    return pijuice_tui._selftest() if args else pijuice_tui.run()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
