"""Hardware in the loop (core/hardware.py): the devices' addresses, this computer's address and networks, and who is
connected to the vehicles' MAVLink ports."""
import ipaddress
import subprocess
import unittest
from unittest import mock

from mrrsim.core import hardware, paths

# Taken from /proc/net/tcp and tcp6 inside WSL: SITL's port 5762 (0x1682) listening and connected to from
# 127.0.0.1, a client's own end of that connection, and port 5772 (0x168C) of an IPv6 socket connected over IPv4.
PROC_NET_TCP = """\
  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   3: 00000000:1682 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000        0 1
   8: 0100007F:1682 0100007F:6E26 01 00000000:00000000 00:00000000 00000000  1000        0 2
   9: 0100007F:6E26 0100007F:1682 01 00000000:00000000 00:00000000 00000000  1000        0 3
   5: 0100007F:66D2 0100007F:168C 01 00000000:00000000 00:00000000 00000000  1000        0 4
  sl  local_address                         remote_address                        st tx_queue rx_queue
   0: 00000000000000000000000000000000:168C 00000000000000000000000000000000:0000 0A 00000000:00000000
   3: 0000000000000000FFFF00000100007F:168C 0000000000000000FFFF00000100007F:66D2 01 00000000:00000000
"""


class Devices(unittest.TestCase):
    def test_ipv4_addresses_are_taken_in_order(self):
        self.assertEqual(hardware.parse_devices(["192.168.4.30", " 10.0.0.7 "]), ["192.168.4.30", "10.0.0.7"])

    def test_anything_else_is_refused_by_name(self):
        for text in ("raspberrypi.local", "fe80::1", "192.168.4", "300.1.1.1", ""):
            with self.assertRaises(hardware.DeviceError) as caught:
                hardware.parse_devices([text])
            self.assertIn(repr(text), str(caught.exception))

    def test_a_device_cannot_fly_two_vehicles(self):
        with self.assertRaisesRegex(hardware.DeviceError, "192.168.4.30 is given twice"):
            hardware.parse_devices(["192.168.4.30", "192.168.4.30"])

    def test_the_mavlink_ports_are_every_vehicles_serial1(self):
        found = hardware.mavlink_ports()
        self.assertEqual((found[0], found[1], found[-1], len(found)), (5762, 5772, 6752, 100))

    def test_the_firewall_script_opens_those_ports_under_these_rule_names(self):
        text = paths.hil_firewall_script().read_text(encoding="utf-8")
        found = hardware.mavlink_ports()
        self.assertIn(f"0..{len(found) - 1} | ForEach-Object {{ \"$({found[0]} + {found[1] - found[0]} * $_)\" }}", text)
        self.assertIn(f'$Rule = "{hardware.FIREWALL_RULE}"', text)
        self.assertIn(f'$WslRule = "{hardware.FIREWALL_RULE_WSL}"', text)


class ThisComputer(unittest.TestCase):
    def test_the_address_is_the_interface_that_reaches_the_device(self):
        sock = mock.MagicMock()
        sock.__enter__.return_value.getsockname.return_value = ("192.168.4.20", 50000)
        with mock.patch.object(hardware.socket, "socket", return_value=sock):
            self.assertEqual(hardware.pc_address_for("192.168.4.30"), "192.168.4.20")
        sock.__enter__.return_value.connect.assert_called_once_with(("192.168.4.30", 9))

    def test_its_networks_come_from_windows(self):
        out = subprocess.CompletedProcess([], 0, "192.168.4.20/24\r\n127.0.0.1/8\r\n\r\n", "")
        with mock.patch.object(hardware.subprocess, "run", return_value=out):
            networks = hardware.local_networks()
        self.assertEqual(networks, [ipaddress.IPv4Network("192.168.4.0/24"), ipaddress.IPv4Network("127.0.0.0/8")])
        self.assertTrue(hardware.on_networks("192.168.4.30", networks))
        self.assertFalse(hardware.on_networks("10.0.0.7", networks))

    def test_no_answer_from_windows_is_none(self):
        for result in (OSError("no powershell"), subprocess.CompletedProcess([], 1, "", "error")):
            with mock.patch.object(hardware.subprocess, "run", side_effect=[result]):
                self.assertIsNone(hardware.local_networks())


class Connections(unittest.TestCase):
    def test_each_vehicles_connected_addresses(self):
        self.assertEqual(hardware.mavlink_peers(PROC_NET_TCP, {0: 5762, 1: 5772, 2: 5782}),
                         {0: {"127.0.0.1"}, 1: {"127.0.0.1"}, 2: set()})

    def test_a_device_on_the_network(self):
        line = "   1: 1404A8C0:1682 1E04A8C0:C350 01 00000000:00000000\n"  # 192.168.4.20:5762 <- 192.168.4.30
        self.assertEqual(hardware.mavlink_peers(line, {0: 5762}), {0: {"192.168.4.30"}})

    def test_an_ipv6_peer_is_not_a_device(self):
        line = "   1: 00000000000000000000000001000000:1682 000080FE00000000FF51D7BA0AE8D9FE:C350 01 0\n"
        self.assertEqual(hardware.mavlink_peers(line, {0: 5762}), {0: set()})


if __name__ == "__main__":
    unittest.main()
