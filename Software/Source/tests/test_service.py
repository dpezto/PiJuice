"""Service-layer checks that need no hardware: firmware image validation and flash reporting."""
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pijuice_service as svc
from pijuice_service import PiJuiceError, PiJuiceService, check_firmware_file


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.image = Path(self.tmp.name, 'PiJuice-V1.6_2021_09_10.elf.binary')
        self.image.write_bytes(b'\xff' * 80000)
        self.service = PiJuiceService(config_path=str(Path(self.tmp.name, 'c.json')), connect=False)
        self.service.pj = SimpleNamespace(config=SimpleNamespace(interface=SimpleNamespace(GetAddress=lambda: 0x14)))

    def tearDown(self):
        self.service.close()
        self.tmp.cleanup()

    def test_function_labels_are_readable_and_named(self):
        from pijuice_service import function_label, function_description, readable
        self.assertEqual(readable('HARD_FUNC_POWER_ON'), 'Power on')
        self.assertEqual(readable('LONG_PRESS1'), 'Long press 1')
        self.assertEqual(readable('PRESS'), 'Press')
        self.assertEqual(function_label('USER_FUNC12'), 'User script 12')
        self.assertEqual(function_label('USER_FUNC12', {'USER_FUNC12': 'Backup'}), 'Backup')
        self.assertIn('60 s', function_description('SYS_FUNC_HALT_POW_OFF'))
        self.assertIn('/x.sh', function_description('USER_FUNC2', {'user_functions': {'USER_FUNC2': '/x.sh'}}))

    def test_led_white_point_maps_writes_and_reads(self):
        from unittest.mock import Mock
        config = Mock()
        config.SetLedConfiguration.return_value = {'error': 'NO_ERROR'}
        config.GetLedConfiguration.return_value = {'error': 'NO_ERROR', 'data': {'function': 'USER_LED', 'parameter': {'r': 60, 'g': 100, 'b': 60}}}
        self.service.pj = SimpleNamespace(config=config)
        self.service.set_led_config('D2', {'function': 'USER_LED', 'parameter': {'r': 200, 'g': 200, 'b': 200}})
        self.assertEqual(config.SetLedConfiguration.call_args.args[1]['parameter'], {'r': 200, 'g': 200, 'b': 200})
        with patch.object(svc, 'notify_service', return_value=0):
            self.service.set_led_white('D2', [60, 100, 60])
            with self.assertRaises(ValueError): self.service.set_led_white('D2', [0, 100, 60])
            with self.assertRaises(ValueError): self.service.set_led_white('D2', [60, 100])
        self.service.set_led_config('D2', {'function': 'USER_LED', 'parameter': {'r': 255, 'g': 255, 'b': 255}})
        self.assertEqual(config.SetLedConfiguration.call_args.args[1]['parameter'], {'r': 60, 'g': 100, 'b': 60})
        self.assertEqual(self.service.get_led_config('D2')['parameter'], {'r': 255, 'g': 255, 'b': 255})
        self.assertEqual(self.service.get_led_white('D1'), [255, 255, 255])
        status = Mock(); status.SetLedState.return_value = {'error': 'NO_ERROR'}
        self.service.pj = SimpleNamespace(config=config, status=status)
        self.service.set_led_state('D2', [255, 255, 255])          # scripts get the white point too
        status.SetLedState.assert_called_once_with('D2', [60, 100, 60])
        self.assertEqual(svc.led_white({'led_limits': {'D1': 50}}, 'D1'), [128, 128, 128])  # old limit migrates

    def test_image_must_look_like_a_pijuice_firmware(self):
        check_firmware_file(str(self.image))
        with self.assertRaisesRegex(PiJuiceError, 'file name'):
            check_firmware_file(str(Path(self.tmp.name, 'firmware.bin')))
        self.image.write_bytes(b'\xff' * 1000)
        with self.assertRaisesRegex(PiJuiceError, '1000 bytes'):
            check_firmware_file(str(self.image))
        with self.assertRaises(PiJuiceError):
            check_firmware_file(str(Path(self.tmp.name, 'PiJuice-V9.9_2030_01_01.elf.binary')))

    def test_flash_pauses_daemon_and_reports_flasher_output(self):
        signals = []
        run = SimpleNamespace(returncode=256 - 9)

        def flash(_argv, stdout, **_kwargs):
            stdout.write('Page 12 programmed successfully\nverify failed 11\n')
            return run
        with patch.object(svc, 'signal_service', side_effect=lambda sig, _pid: signals.append(sig)), \
             patch.object(svc.subprocess, 'run', side_effect=flash) as popen:
            with self.assertRaisesRegex(PiJuiceError, 'PAGE_VERIFY_ERROR.*verify failed 11'):
                self.service.flash_firmware(str(self.image))
            self.assertEqual(signals, ['SIGUSR1', 'SIGUSR2'])
            self.assertEqual(popen.call_args.args[0], ['pijuiceboot', '14', str(self.image), '1'])
            self.assertTrue(popen.call_args.kwargs['start_new_session'])  # out of reach of Ctrl-C and SIGHUP
            run.returncode = 0
            self.assertEqual(self.service.flash_firmware(str(self.image)), 0)
        with patch.object(svc.subprocess, 'run') as popen:
            with self.assertRaises(PiJuiceError):
                self.service.flash_firmware(str(Path(self.tmp.name, 'x.bin')))
            popen.assert_not_called()  # a bad image never reaches the flasher

    def test_flash_waits_for_the_paused_daemon_to_leave_the_bus(self):
        order = []
        with patch.object(svc, 'signal_service', side_effect=lambda sig, _pid: order.append(sig) or 0), \
             patch.object(svc.time, 'sleep', side_effect=lambda s: order.append(('sleep', s))), \
             patch.object(svc.subprocess, 'run', side_effect=lambda *a, **k: order.append('flash') or
                          SimpleNamespace(returncode=0, stdout='')) as run:
            self.service.flash_firmware(str(self.image))
        self.assertEqual(order, ['SIGUSR1', ('sleep', svc.FLASH_QUIESCE_S), 'flash', 'SIGUSR2'])
        self.assertEqual(run.call_args.kwargs['timeout'], svc.FLASH_TIMEOUT_S)

    def test_wakeup_restore_record_gets_both_halves(self):
        rtc = SimpleNamespace(
            SetAlarm=lambda alarm: {'error': 'NO_ERROR'},
            SetWakeupEnabled=lambda on: {'error': 'NO_ERROR'},
            GetControlStatus=lambda: {'error': 'NO_ERROR', 'data': {'alarm_wakeup_enabled': True}},
            GetAlarm=lambda: {'error': 'NO_ERROR', 'data': {'hour': 6, 'minute': 0}})
        self.service.pj.rtcAlarm = rtc
        load = lambda: svc.load_config(self.service.config_path)['wakeup_alarm']
        self.service.set_alarm({'hour': 7, 'minute': 30})  # wakeup was already on
        self.assertEqual(load(), {'alarm': {'hour': 7, 'minute': 30}, 'enabled': True})
        Path(self.service.config_path).unlink()
        self.service.set_wakeup_enabled(True)               # schedule set elsewhere
        self.assertEqual(load(), {'enabled': True, 'alarm': {'hour': 6, 'minute': 0}})

    def test_semver_and_legacy_firmware_versions_compare(self):
        from pijuice_service import latest_firmware, pack_version, version_tuple
        self.assertEqual(version_tuple('1.7.0'), (1, 7, 0))
        self.assertEqual(version_tuple('1.6'), (1, 6, 0))
        self.assertEqual(version_tuple(None), (0, 0, 0))
        self.assertGreater(version_tuple('1.7.0'), version_tuple('1.6'))
        self.assertGreater(version_tuple('1.10.0'), version_tuple('1.9.2'))  # not a string compare
        self.assertEqual((pack_version('1.6'), pack_version('1.7.0')), (0x16, 0x17))  # feature checks
        fw_dir = Path(self.tmp.name, 'firmware')
        fw_dir.mkdir()
        for name in ('PiJuice-V1.6_2021_09_10.elf.binary', 'PiJuice-V1.7.0_2026_10_21.elf.binary', 'notes.txt'):
            Path(fw_dir, name).write_bytes(b'')
        self.assertEqual(latest_firmware(str(fw_dir)),
                         ('1.7.0', str(Path(fw_dir, 'PiJuice-V1.7.0_2026_10_21.elf.binary'))))
        self.assertEqual(latest_firmware(str(Path(self.tmp.name, 'missing'))), (None, None))
        check_firmware_file(str(self.image))  # the legacy x.y name still passes
        semver = Path(self.tmp.name, 'PiJuice-V1.7.0_2026_10_21.elf.binary')
        semver.write_bytes(b'\xff' * 80000)
        check_firmware_file(str(semver))

    def test_low_energy_warnings_name_the_missing_half(self):
        from pijuice_service import low_energy_warnings
        halt = {'enabled': True, 'function': 'SYS_FUNC_HALT_POW_OFF'}
        both = {'system_task': {'enabled': True, 'min_charge': {'enabled': True}, 'min_bat_voltage': {'enabled': True}},
                'system_events': {'low_charge': halt, 'low_battery_voltage': halt}}
        self.assertEqual(low_energy_warnings(both), [])
        missing = {'system_task': {'enabled': True}, 'system_events': both['system_events']}  # typhon 2026-10-21
        self.assertIn('default', low_energy_warnings(missing)[0])
        off = dict(both, system_task={'enabled': False})
        self.assertEqual(len(low_energy_warnings(off)), 2)
        no_action = dict(both, system_events={})
        self.assertIn('no action', low_energy_warnings(no_action)[0])

    def test_a_damaged_config_is_never_overwritten(self):
        path = Path(self.service.config_path)
        for damaged in ('{"system_task": {"enabled": true},}', '[]'):
            path.write_text(damaged)
            with self.assertRaises(ValueError):
                self.service.save_sections(system_events={})
            self.assertEqual(path.read_text(), damaged)

    def test_signal_goes_direct_and_uses_sudo_only_when_refused(self):
        pid = Path(self.tmp.name, 'pid')
        with patch.object(svc.os, 'kill') as kill, patch.object(svc.subprocess, 'call', return_value=0) as call:
            for bad in ('0', '-1', '1', 'x'):
                pid.write_text(bad)
                self.assertEqual(svc.signal_service('SIGHUP', str(pid)), -1)
            kill.assert_not_called()
            pid.write_text('4242')
            self.assertEqual(svc.signal_service('SIGHUP', str(pid)), 0)
            call.assert_not_called()
            kill.side_effect = PermissionError
            svc.signal_service('SIGHUP', str(pid))
            self.assertEqual(call.call_args.args[0], ['sudo', '-n', '-u', 'pijuice', 'kill', '-SIGHUP', '4242'])

    def test_script_problem_names_what_the_service_rejects(self):
        script = Path(self.tmp.name, 'run.sh')
        self.assertIn('No such file', svc.script_problem(str(script)))
        script.write_text('#!/bin/sh')
        script.chmod(0o644)
        self.assertIn('executable', svc.script_problem(str(script)))
        self.assertIn('spaces', svc.script_problem('/a b.sh'))


if __name__ == '__main__':
    unittest.main()
