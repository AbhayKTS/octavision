import os
import sys
import types
import unittest
from unittest.mock import patch

from hardware_alerts import HardwareAlerts


class FakeDevice:
    def __init__(self, pin, **kwargs):
        self.pin = pin
        self.actions = []

    def on(self): self.actions.append('on')
    def off(self): self.actions.append('off')
    def close(self): self.actions.append('close')


class HardwareAlertsTests(unittest.TestCase):
    def test_red_only_mode(self):
        env = {'OCTAVISION_HARDWARE_ENABLED': '1', 'OCTAVISION_GPIO_RED': '17', 'OCTAVISION_BUZZER_SECONDS': '0.1'}
        with patch.dict(os.environ, env, clear=True), patch.dict(sys.modules, {'gpiozero': types.SimpleNamespace(DigitalOutputDevice=FakeDevice)}):
            hw = HardwareAlerts()
            hw.notify(1)
            hw.queue.join()
            self.assertEqual(hw.red.actions, ['on', 'off'])
            self.assertIsNone(hw.buzzer)
            self.assertEqual(hw.status()['signalled'], 1)
            hw.close()

    def test_disabled_by_default(self):
        with patch.dict(os.environ, {'OCTAVISION_HARDWARE_ENABLED': '0'}):
            hw = HardwareAlerts()
            hw.notify(1)
            self.assertFalse(hw.status()['available'])
            self.assertEqual(hw.status()['queued'], 0)

    def test_every_queued_alert_gets_a_pulse(self):
        env = {'OCTAVISION_HARDWARE_ENABLED': '1', 'OCTAVISION_GPIO_BUZZER': '17',
               'OCTAVISION_GPIO_RED': '18', 'OCTAVISION_GPIO_GREEN': '22',
               'OCTAVISION_GPIO_BLUE': '23', 'OCTAVISION_BUZZER_SECONDS': '0.1'}
        with patch.dict(os.environ, env), patch.dict(sys.modules, {'gpiozero': types.SimpleNamespace(DigitalOutputDevice=FakeDevice)}):
            hw = HardwareAlerts()
            hw.notify(1)
            hw.notify(2)
            hw.queue.join()
            self.assertEqual(hw.buzzer.actions, ['on', 'off', 'on', 'off'])
            self.assertEqual(hw.status()['signalled'], 2)
            hw.close()

    def test_duplicate_pins_fail_closed(self):
        env = {'OCTAVISION_HARDWARE_ENABLED': '1', 'OCTAVISION_GPIO_BUZZER': '17',
               'OCTAVISION_GPIO_RED': '17', 'OCTAVISION_GPIO_GREEN': '22', 'OCTAVISION_GPIO_BLUE': '23'}
        with patch.dict(os.environ, env), patch.dict(sys.modules, {'gpiozero': types.SimpleNamespace(DigitalOutputDevice=FakeDevice)}):
            with self.assertLogs('hardware_alerts', level='ERROR'):
                hw = HardwareAlerts()
            self.assertFalse(hw.available)
            self.assertIn('distinct', hw.error)
