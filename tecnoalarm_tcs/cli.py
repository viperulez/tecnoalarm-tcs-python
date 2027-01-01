"""Tecnoalarm TCS Cloud command-line interface."""

import argparse
import os
import sys
import time

from . import client as tcs


def _client(args) -> tcs.TCSClient:
    email = args.email or os.environ.get("TECNOALARM_TCS_EMAIL")
    password = args.password or os.environ.get("TECNOALARM_TCS_PASSWORD")
    if not email or not password:
        print(
            "Error: credentials required.\n"
            "Use --email/--password or set TECNOALARM_TCS_EMAIL and TECNOALARM_TCS_PASSWORD.",
            file=sys.stderr,
        )
        sys.exit(1)
    lang = args.lang or os.environ.get("TECNOALARM_TCS_LANG", "it")
    c = tcs.TCSClient(email, password, lang=lang)
    c.connect(otp=getattr(args, "otp", None))
    return c


def _load_panel(c: tcs.TCSClient, args) -> tcs.Panel:
    panel_id = args.panel or os.environ.get("TECNOALARM_TCS_PANEL")
    panels = c.get_panels()

    if panel_id:
        for p in panels:
            if p.ident_sign == panel_id or p.serial == panel_id:
                c.load_panel(p)
                return p
        print(f"Error: panel '{panel_id}' not found.", file=sys.stderr)
        sys.exit(1)

    if len(panels) == 1:
        c.load_panel(panels[0])
        return panels[0]

    if not panels:
        print("Error: no panels found on this account.", file=sys.stderr)
        sys.exit(1)

    print("Error: multiple panels found, specify one with --panel:", file=sys.stderr)
    for p in panels:
        print(f"  {p.ident_sign}  {p.model_name:8s}  {p.description}", file=sys.stderr)
    sys.exit(1)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def cmd_panels(args):
    c = _client(args)
    for p in c.get_panels():
        print(f"{p.ident_sign}  {p.model_name:8s}  {p.description}")


def cmd_status(args):
    c = _client(args)
    panel = _load_panel(c, args)
    m = c.get_monitor(panel)
    print(f"Panel:       {m.ident_sign}")
    print(f"Alive:       {m.alive}")
    print(f"Armed:       {m.armed}")
    print(f"Firmware:    {m.fw}")
    print(f"Datetime:    {m.datetime}")
    flags = []
    for name, val in [
        ("ALERT", m.alert_live),
        ("alert-mem", m.alert_mem),
        ("ANOMALY", m.anomaly_live),
        ("anomaly-mem", m.anomaly_mem),
        ("BATTERY", m.battery_live),
        ("battery-mem", m.battery_mem),
        ("FAIL", m.fail),
        ("isolation", m.isolation),
        ("maintenance", m.maintenance),
        ("mask", m.mask),
        ("POWERLESS", m.powerless_live),
        ("powerless-mem", m.powerless_mem),
        ("ROBBERY", m.robbery),
        ("TAMPER", m.tamper_live),
        ("tamper-mem", m.tamper_mem),
    ]:
        if val:
            flags.append(name)
    print(f"Flags:       {', '.join(flags) if flags else 'none'}")


def cmd_programs(args):
    c = _client(args)
    _load_panel(c, args)
    for p in c.get_programs():
        state = "ARMED" if p.armed else "disarmed"
        if p.partial:
            state = "PARTIAL"
        extra = []
        if p.alarm:
            extra.append("ALARM")
        if p.mem_alarm:
            extra.append("mem-alarm")
        if p.prealarm:
            extra.append("prealarm")
        suffix = f"  [{', '.join(extra)}]" if extra else ""
        print(f"  {p.index}: {state}{suffix}")


def cmd_arm(args):
    c = _client(args)
    _load_panel(c, args)
    exclude = [int(z) for z in args.exclude.split(",")] if args.exclude else None
    open_zones = c.arm(args.index, exclude_zones=exclude)
    if open_zones:
        print(f"Warning: open zones: {open_zones}")
    else:
        print(f"Program {args.index} armed.")


def cmd_disarm(args):
    c = _client(args)
    _load_panel(c, args)
    c.disarm(args.index)
    print(f"Program {args.index} disarmed.")


def cmd_remotes(args):
    c = _client(args)
    _load_panel(c, args)
    for i, active in enumerate(c.get_remotes()):
        print(f"  {i}: {'ON' if active else 'off'}")


def cmd_remote_on(args):
    c = _client(args)
    _load_panel(c, args)
    c.remote_on(args.index)
    print(f"Remote {args.index} activated.")


def cmd_remote_off(args):
    c = _client(args)
    _load_panel(c, args)
    c.remote_off(args.index)
    print(f"Remote {args.index} deactivated.")


def cmd_zones(args):
    c = _client(args)
    _load_panel(c, args)
    for z in c.get_zones():
        if not z.allocated:
            continue
        extra = []
        if z.in_fail:
            extra.append("FAIL")
        if z.in_low_battery:
            extra.append("LOW-BAT")
        suffix = f"  [{', '.join(extra)}]" if extra else ""
        print(f"  {z.index}: {z.status:8s}  {z.description}{suffix}")


def cmd_isolate(args):
    c = _client(args)
    _load_panel(c, args)
    c.isolate(args.index)
    print(f"Zone {args.index} isolated.")


def cmd_reintegrate(args):
    c = _client(args)
    _load_panel(c, args)
    c.reintegrate(args.index)
    print(f"Zone {args.index} reintegrated.")


def cmd_mem_clear(args):
    c = _client(args)
    _load_panel(c, args)
    c.clear_memory()
    print("Alarm memory cleared.")


def cmd_events(args):
    c = _client(args)
    _load_panel(c, args)
    for e in c.get_events(args.page):
        print(f"  {e.date} {e.time}  {e.description}")


def cmd_watch(args):
    c = _client(args)
    panel = _load_panel(c, args)
    interval = args.interval
    print(f"Watching {panel.ident_sign} every {interval}s (Ctrl+C to stop)")
    try:
        while True:
            m = c.get_monitor(panel)
            flags = []
            if m.armed:
                flags.append("ARMED")
            if m.alert_live:
                flags.append("ALERT")
            if m.robbery:
                flags.append("ROBBERY")
            if m.tamper_live:
                flags.append("TAMPER")
            if m.fail:
                flags.append("FAIL")
            status = ", ".join(flags) if flags else "OK"
            print(f"[{m.datetime}] {status}")
            c.keep_alive()
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\nStopped.")


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------


def main():
    parser = argparse.ArgumentParser(
        prog="tecnoalarm-tcs",
        description="Tecnoalarm TCS Cloud client",
    )
    parser.add_argument("--email", help="Account email (or TECNOALARM_TCS_EMAIL env)")
    parser.add_argument("--password", help="Account password (or TECNOALARM_TCS_PASSWORD env)")
    parser.add_argument("--panel", help="Panel identifier, e.g. tp042.3042053 (or TECNOALARM_TCS_PANEL env)")
    parser.add_argument("--lang", default=None, help="Language code (default: it)")
    parser.add_argument("--otp", help="OTP code for two-factor authentication")

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("panels", help="List all panels")
    sub.add_parser("status", help="Show panel monitor status")
    sub.add_parser("programs", help="Show program status")

    p = sub.add_parser("arm", help="Arm a program")
    p.add_argument("index", type=int)
    p.add_argument("--exclude", help="Comma-separated zone indices to exclude")

    p = sub.add_parser("disarm", help="Disarm a program")
    p.add_argument("index", type=int)

    sub.add_parser("remotes", help="Show remote output status")

    p = sub.add_parser("remote-on", help="Activate a remote output")
    p.add_argument("index", type=int)

    p = sub.add_parser("remote-off", help="Deactivate a remote output")
    p.add_argument("index", type=int)

    sub.add_parser("zones", help="Show zone status")

    p = sub.add_parser("isolate", help="Isolate (bypass) a zone")
    p.add_argument("index", type=int)

    p = sub.add_parser("reintegrate", help="Reintegrate (restore) a zone")
    p.add_argument("index", type=int)

    sub.add_parser("mem-clear", help="Clear alarm memory")

    p = sub.add_parser("events", help="Show event log")
    p.add_argument("--page", type=int, default=0, help="Page number (0 = most recent)")

    p = sub.add_parser("watch", help="Continuously monitor panel status")
    p.add_argument("--interval", type=int, default=30, help="Seconds between polls")

    args = parser.parse_args()

    cmds = {
        "panels": cmd_panels,
        "status": cmd_status,
        "programs": cmd_programs,
        "arm": cmd_arm,
        "disarm": cmd_disarm,
        "remotes": cmd_remotes,
        "remote-on": cmd_remote_on,
        "remote-off": cmd_remote_off,
        "zones": cmd_zones,
        "isolate": cmd_isolate,
        "reintegrate": cmd_reintegrate,
        "mem-clear": cmd_mem_clear,
        "events": cmd_events,
        "watch": cmd_watch,
    }

    try:
        cmds[args.command](args)
    except tcs.OTPRequired:
        print("Error: OTP code required (use --otp <code>)", file=sys.stderr)
        sys.exit(1)
    except tcs.AuthError as e:
        print(f"Auth error: {e}", file=sys.stderr)
        sys.exit(1)
    except tcs.TCSError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
