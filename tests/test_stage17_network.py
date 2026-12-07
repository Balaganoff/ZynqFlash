import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from zynqflash.network import config_text, report_state, stage_remote, validate_config
from zynqflash.builder import configure_rootfs_network


SCRIPT = Path(__file__).parents[1] / 'buildroot/external/board/zynqflash/overlay/etc/init.d/S39network-config'


class FakeSSH:
    def __init__(self):
        self.script = None
        self.mutate = False

    def run(self, script, *, mutate=False, **kwargs):
        self.script = script
        self.mutate = mutate
        return 'staged\n'


class NetworkConfigTests(unittest.TestCase):
    def test_firmware_builder_overlays_dhcp_hostname_and_network_service(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);tree=root/'target';overlay=root/'overlay'
            (overlay/'etc/init.d').mkdir(parents=True)
            (overlay/'etc/network').mkdir(parents=True)
            (overlay/'etc/init.d/S39network-config').write_text('#!/bin/sh\n')
            (overlay/'etc/network/interfaces').write_text('auto eth0\niface eth0 inet dhcp\n')
            configure_rootfs_network(tree,overlay)
            self.assertEqual((tree/'etc/hostname').read_text(),'zynqflash\n')
            self.assertIn('inet dhcp',(tree/'etc/network/interfaces').read_text())
            self.assertTrue((tree/'etc/init.d/S39network-config').stat().st_mode & 0o111)

    def test_dhcp_configuration_contains_no_static_address(self):
        config = validate_config('dhcp')
        text = config_text(config)
        self.assertIn('MODE=dhcp', text)
        self.assertIn('HOSTNAME=zynqflash', text)
        self.assertNotIn('ADDRESS=', text)

    def test_static_address_gateway_and_dns_are_validated(self):
        config = validate_config('static', 'radio-node', '192.168.1.60', 24,
                                 '192.168.1.1', '1.1.1.1,8.8.8.8')
        self.assertEqual(config['netmask'], '255.255.255.0')
        self.assertEqual(config['dns'], ['1.1.1.1', '8.8.8.8'])
        self.assertIn('PREFIX=24', config_text(config))

    def test_rejects_out_of_subnet_gateway_and_invalid_hostname(self):
        with self.assertRaises(ValueError):
            validate_config('static', address='192.168.1.60', prefix=24, gateway='192.168.2.1')
        with self.assertRaises(ValueError):
            validate_config('dhcp', hostname='bad_name')

    def test_dhcp_report_extracts_lease_route_dns_and_hostname(self):
        raw = '''HOSTNAME=zynqflash
IFCONFIG_BEGIN
eth0 inet addr:192.168.1.77 Bcast:192.168.1.255 Mask:255.255.255.0
IFCONFIG_END
ROUTE_BEGIN
0.0.0.0 192.168.1.1 0.0.0.0 UG 0 0 0 eth0
ROUTE_END
RESOLV_BEGIN
nameserver 192.168.1.1
RESOLV_END
UDHCPC=123
PERSISTED_BEGIN
MODE=dhcp
PERSISTED_END
'''
        result = report_state(raw)
        self.assertEqual(result['ipv4'], '192.168.1.77')
        self.assertEqual(result['default_gateway'], '192.168.1.1')
        self.assertEqual(result['dns_servers'], ['192.168.1.1'])
        self.assertEqual(result['hostname'], 'zynqflash')

    def test_network_change_backup_and_watchdog_precede_interface_restart(self):
        ssh = FakeSSH()
        stage_remote(ssh, validate_config('dhcp'), '1234567890abcdef', 150)
        self.assertTrue(ssh.mutate)
        self.assertLess(ssh.script.index('interfaces.before'), ssh.script.index('pending'))
        self.assertLess(ssh.script.index('pending'), ssh.script.index('S40network restart'))
        self.assertIn('sleep 150', ssh.script)
        self.assertIn('network.was-absent', ssh.script)

    def test_boot_recovers_unconfirmed_network_transaction(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            config = root/'network.conf'
            interfaces = root/'interfaces'
            hostname = root/'hostname'
            resolv = root/'resolv.conf'
            txnroot = root/'transactions'
            txn = txnroot/'abc';txn.mkdir(parents=True)
            config.write_text('MODE=dhcp\nHOSTNAME=newname\n')
            interfaces.write_text('unconfirmed interface\n')
            hostname.write_text('newname\n')
            resolv.write_text('new resolver\n')
            (txn/'pending').touch();(txn/'network.was-absent').touch()
            (txn/'interfaces.before').write_text('old interface\n')
            (txn/'hostname.before').write_text('oldname\n')
            (txn/'resolv.before').write_text('old resolver\n')
            hostcmd=root/'hostname-bin';hostcmd.write_text('#!/bin/sh\nexit 0\n');hostcmd.chmod(0o755)
            env=os.environ.copy();env.update({
                'ZYNQFLASH_NETWORK_CONFIG':str(config),
                'ZYNQFLASH_INTERFACES_FILE':str(interfaces),
                'ZYNQFLASH_HOSTNAME_FILE':str(hostname),
                'ZYNQFLASH_RESOLV_FILE':str(resolv),
                'ZYNQFLASH_NETWORK_TXN_ROOT':str(txnroot),
                'ZYNQFLASH_NETWORK_LOG':str(root/'log'),
                'ZYNQFLASH_HOSTNAME_BIN':str(hostcmd),
            })
            subprocess.run([str(SCRIPT),'start'],env=env,check=True)
            self.assertFalse((txn/'pending').exists())
            self.assertFalse(config.exists())
            self.assertEqual(interfaces.read_text(),'old interface\n')
            self.assertEqual(hostname.read_text(),'oldname\n')
            self.assertEqual(resolv.read_text(),'old resolver\n')

    def test_init_script_applies_dhcp_hostname_and_clears_stale_static_dns(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);config=root/'network.conf';interfaces=root/'interfaces'
            hostname=root/'hostname';resolv=root/'resolv.conf';txns=root/'transactions'
            config.write_text('MODE=dhcp\nHOSTNAME=zynqflash\n')
            runtime = root/'run'
            runtime.mkdir()
            resolver_target = runtime/'resolv.conf'
            resolver_target.write_text('nameserver 1.1.1.1\n')
            resolv.symlink_to('run/resolv.conf')
            hostcmd=root/'hostname-bin';hostcmd.write_text('#!/bin/sh\nexit 0\n');hostcmd.chmod(0o755)
            env=os.environ.copy();env.update({
                'ZYNQFLASH_NETWORK_CONFIG':str(config),
                'ZYNQFLASH_INTERFACES_FILE':str(interfaces),
                'ZYNQFLASH_HOSTNAME_FILE':str(hostname),
                'ZYNQFLASH_RESOLV_FILE':str(resolv),
                'ZYNQFLASH_NETWORK_TXN_ROOT':str(txns),
                'ZYNQFLASH_NETWORK_LOG':str(root/'log'),
                'ZYNQFLASH_HOSTNAME_BIN':str(hostcmd),
            })
            subprocess.run([str(SCRIPT),'start'],env=env,check=True)
            self.assertIn('iface eth0 inet dhcp',interfaces.read_text())
            self.assertEqual(hostname.read_text(),'zynqflash\n')
            self.assertTrue(resolv.is_symlink())
            self.assertEqual(resolver_target.read_text(),'')


if __name__ == '__main__':
    unittest.main()
