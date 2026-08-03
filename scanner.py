#!/usr/bin/env python3
"""
============================================================
 BLE Surveillance & Smart-Glasses Detector (Linux)
============================================================
INSTALL GUIDE
------------------------------------------------------------
1. Python 3.8+ and BlueZ (Linux's Bluetooth stack) are required.
   Most distros ship BlueZ already. If yours doesn't:
       Debian/Ubuntu:  sudo apt install bluetooth bluez
       Fedora:         sudo dnf install bluez
       Arch:           sudo pacman -S bluez bluez-utils

   Make sure the service is running:
       sudo systemctl status bluetooth

2. Scanning goes through BlueZ's D-Bus API, so it normally works
   as a regular user (no root/sudo needed). If you hit a
   permission error, add your user to the 'bluetooth' group and
   log out/in:
       sudo usermod -aG bluetooth $USER

3. Install the Python dependencies:
       pip install -r requirements.txt
   (or directly: pip install bleak colorama)

4. Run the scanner:
       python3 scanner.py

   Press Ctrl+C to stop.
------------------------------------------------------------
WHAT THIS DOES
This passively listens to public Bluetooth Low Energy (BLE)
advertisement packets - the same broadcasts any nearby phone or
BLE receiver can hear - and flags devices that look like they
could be Meta/Facebook smart glasses (e.g. Ray-Ban Meta) or an
unidentified wearable lingering nearby.

Matches are heuristics, not proof. An alert is a lead worth a
closer look, not a confirmed detection - unnamed phones, earbuds,
and other everyday BLE gadgets can trigger the proximity rule too.
============================================================
"""

import asyncio
import time
from dataclasses import dataclass

from bleak import BleakScanner
from colorama import init as colorama_init, Fore, Style

colorama_init(autoreset=True)

SCAN_INTERVAL = 4.0            # seconds per scan pass (also sets refresh rate)
META_COMPANY_ID = 0x032F       # 815 decimal - Meta/Oculus BLE company ID
NAME_KEYWORDS = ("ray-ban", "meta", "stories", "snap", "spectacles")
NEAR_RSSI = -60                # dBm at/above this = "Near / Same Room"
FAR_RSSI = -80                 # dBm at/below this = "Far / Passing By"
UNKNOWN_DWELL_SECONDS = 30     # unnamed+strong-signal duration to flag


@dataclass
class Tracked:
    name: str
    rssi: int
    first_seen: float
    last_seen: float


def proximity_label(rssi):
    if rssi >= NEAR_RSSI:
        return "NEAR (same room)"
    if rssi <= FAR_RSSI:
        return "FAR (passing by)"
    return "MEDIUM"


def classify(name, rssi, manufacturer_data, first_seen, now):
    reasons = []
    lname = (name or "").lower()

    if any(keyword in lname for keyword in NAME_KEYWORDS):
        reasons.append("name match")

    if META_COMPANY_ID in (manufacturer_data or {}):
        reasons.append("Meta company ID (0x032F)")

    if not name and rssi >= NEAR_RSSI and (now - first_seen) >= UNKNOWN_DWELL_SECONDS:
        reasons.append(f"unnamed device close >{UNKNOWN_DWELL_SECONDS}s")

    return reasons


def alert_sound():
    # Terminal bell - works across Linux terminals with no extra dependencies.
    print("\a", end="", flush=True)


async def scan_once(tracked_devices):
    now = time.time()
    discovered = await BleakScanner.discover(timeout=SCAN_INTERVAL, return_adv=True)

    rows = []
    seen_addresses = set()

    for address, (device, adv) in discovered.items():
        seen_addresses.add(address)
        name = device.name or adv.local_name
        rssi = adv.rssi if adv.rssi is not None else -127
        manufacturer_data = adv.manufacturer_data

        prior = tracked_devices.get(address)
        first_seen = prior.first_seen if prior else now

        reasons = classify(name, rssi, manufacturer_data, first_seen, now)

        tracked_devices[address] = Tracked(
            name=name or "(unnamed)",
            rssi=rssi,
            first_seen=first_seen,
            last_seen=now,
        )

        rows.append((address, name or "(unnamed)", rssi, proximity_label(rssi), reasons))

    # Drop devices not seen this pass so the table reflects current air, not history.
    for address in list(tracked_devices):
        if address not in seen_addresses:
            del tracked_devices[address]

    return rows


def print_table(rows):
    header = f"{'DEVICE NAME':<28}{'MAC ADDRESS':<20}{'RSSI':>7}   {'PROXIMITY':<18}"
    print(header)
    print("-" * len(header))

    for address, name, rssi, proximity, reasons in sorted(rows, key=lambda r: r[2], reverse=True):
        line = f"{name:<28}{address:<20}{rssi:>6}dBm   {proximity:<18}"
        if reasons:
            print(Fore.RED + Style.BRIGHT + line + f"  <-- ALERT: {', '.join(reasons)}")
            alert_sound()
        else:
            print(line)


async def main():
    tracked_devices = {}
    print("Starting BLE scan (Ctrl+C to stop)...")
    try:
        while True:
            rows = await scan_once(tracked_devices)
            print(f"\n=== Scan @ {time.strftime('%H:%M:%S')} ===")
            print_table(rows)
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    asyncio.run(main())
