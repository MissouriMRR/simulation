"""
Hardware in the loop: devices on the network (a Raspberry Pi running the
drone's code, for example) that fly the simulated vehicles instead of a
script, one device per vehicle. A device connects to its vehicle's MAVLink
port (SERIAL1) at this computer's address and gets the camera pictures at its
own address.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import subprocess
from pathlib import Path
from typing import Iterable

from . import paths, ports

FIREWALL_RULE = "MRRSimulator-HIL-MAVLink"
FIREWALL_RULE_WSL = "MRRSimulator-HIL-MAVLink-WSL"

_ESTABLISHED = "01"  # a connection's state in /proc/net/tcp


class DeviceError(ValueError):
    """A device address that cannot be used."""


def parse_devices(texts: Iterable[str]) -> list[str]:
    """The devices' IPv4 addresses, one per vehicle in order. A host name, an
    IPv6 address or an address given twice is an error naming it."""
    devices: list[str] = []
    for text in texts:
        try:
            address = str(ipaddress.IPv4Address(text.strip()))
        except ipaddress.AddressValueError:
            raise DeviceError(
                f"{text!r} is not an IPv4 address (like 192.168.4.30)"
            ) from None
        if address in devices:
            raise DeviceError(
                f"{address} is given twice: one device flies one vehicle"
            )
        devices.append(address)
    return devices


def devices_from_text(text: str) -> list[str]:
    """The devices typed in the window: addresses separated by commas or
    spaces (see parse_devices)."""
    return parse_devices(word for word in re.split(r"[\s,]+", text) if word)


def devices_file() -> Path:
    """The file the window remembers the typed device addresses in
    (MRRSIM_DEVICES_FILE changes it, for tests)."""
    override = os.environ.get("MRRSIM_DEVICES_FILE")
    return Path(override) if override else paths.work_dir() / "devices.json"


def load_devices() -> str:
    """The device addresses last typed in the window; "" when there are none
    or the file is missing or damaged."""
    try:
        data = json.loads(devices_file().read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return ""
    addresses = data.get("addresses") if isinstance(data, dict) else None
    return addresses if isinstance(addresses, str) else ""


def save_devices(text: str) -> None:
    """Remember the device addresses typed in the window."""
    try:
        devices_file().parent.mkdir(parents=True, exist_ok=True)
        devices_file().write_text(
            json.dumps({"addresses": text.strip()}, indent=2) + "\n", encoding="utf-8"
        )
    except OSError:
        pass  # not being able to remember is no reason to stop a run


def mavlink_ports() -> list[int]:
    """Every vehicle's MAVLink port (SERIAL1), the ports a device connects to."""
    return [ports.vehicle_ports(i).dronekit for i in range(ports.MAX_VEHICLES)]


def pc_address_for(device: str) -> str:
    """The address of this computer's network interface that reaches `device`:
    the address the device connects to."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((device, 9))  # UDP: picks the route, sends nothing
        return sock.getsockname()[0]


def local_networks() -> list[ipaddress.IPv4Network] | None:
    """The IPv4 networks of this computer's interfaces, or None when Windows
    could not be asked."""
    try:
        out = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "Get-NetIPAddress -AddressFamily IPv4 | ForEach-Object "
                '{ "$($_.IPAddress)/$($_.PrefixLength)" }',
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    networks = []
    for line in out.stdout.split():
        try:
            networks.append(ipaddress.IPv4Interface(line).network)
        except ValueError:
            continue
    return networks


def on_networks(device: str, networks: Iterable[ipaddress.IPv4Network]) -> bool:
    """Whether the device is on one of these networks."""
    address = ipaddress.IPv4Address(device)
    return any(address in network for network in networks)


def _address_and_port(field: str) -> tuple[str, int] | None:
    """An "ADDRESS:PORT" field of /proc/net/tcp or tcp6: hex, the address as
    32-bit words each in little-endian order. None for an IPv6 address that is
    not an IPv4 one (::ffff:a.b.c.d)."""
    address, port = field.split(":")
    raw = bytes.fromhex(address)
    raw = b"".join(raw[i:i + 4][::-1] for i in range(0, len(raw), 4))
    if len(raw) == 16:
        if raw[:12] != bytes(10) + b"\xff\xff":
            return None
        raw = raw[12:]
    return socket.inet_ntoa(raw), int(port, 16)


def mavlink_peers(proc_net_tcp: str, vehicle_ports: dict[int, int]) -> dict[int, set[str]]:
    """Who is connected to each vehicle's MAVLink port, from the text of
    /proc/net/tcp (and tcp6) inside WSL: {vehicle: {remote addresses}}.
    `vehicle_ports` maps each vehicle to its MAVLink port."""
    vehicle_of = {port: vehicle for vehicle, port in vehicle_ports.items()}
    peers: dict[int, set[str]] = {vehicle: set() for vehicle in vehicle_ports}
    for line in proc_net_tcp.splitlines():
        fields = line.split()
        if len(fields) < 4 or fields[3] != _ESTABLISHED or ":" not in fields[1]:
            continue
        local, remote = _address_and_port(fields[1]), _address_and_port(fields[2])
        if local is None or remote is None or local[1] not in vehicle_of:
            continue
        peers[vehicle_of[local[1]]].add(remote[0])
    return peers
