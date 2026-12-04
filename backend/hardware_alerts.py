"""Optional local GPIO indicator. Alert recording never depends on GPIO."""
import atexit
import logging
import os
import queue
import threading
import time

log = logging.getLogger(__name__)


class HardwareAlerts:
    def __init__(self):
        self.enabled = os.getenv('OCTAVISION_HARDWARE_ENABLED', '').lower() in ('1', 'true', 'yes')
        self.available = False
        self.error = None
        self.sent = 0
        self.queue = queue.Queue(maxsize=256)
        self.devices = []
        if not self.enabled:
            return
        try:
            from gpiozero import DigitalOutputDevice
            names = ('BUZZER', 'RED', 'GREEN', 'BLUE')
            pins = {name: int(os.environ['OCTAVISION_GPIO_' + name]) for name in names
                    if os.getenv('OCTAVISION_GPIO_' + name)}
            if 'RED' not in pins:
                raise ValueError('Configure a red alert LED GPIO pin.')
            if len(set(pins.values())) != len(pins) or any(pin < 2 or pin > 27 for pin in pins.values()):
                raise ValueError('Configure distinct BCM GPIO numbers between 2 and 27.')
            self.duration = float(os.getenv('OCTAVISION_BUZZER_SECONDS', '0.5'))
            if not 0.1 <= self.duration <= 2:
                raise ValueError('Buzzer duration must be between 0.1 and 2 seconds.')
            led_high = os.getenv('OCTAVISION_LED_ACTIVE_HIGH', '1') == '1'
            buzzer_high = os.getenv('OCTAVISION_BUZZER_ACTIVE_HIGH', '1') == '1'
            self.buzzer = self.red = self.green = self.blue = None
            for name, pin in pins.items():
                device = DigitalOutputDevice(pin, active_high=buzzer_high if name == 'BUZZER' else led_high, initial_value=False)
                self.devices.append(device)
                setattr(self, name.lower(), device)
            if self.green:
                self.green.on()
            self.available = True
            threading.Thread(target=self._run, daemon=True, name='gpio-alerts').start()
            atexit.register(self.close)
        except Exception as exc:
            self.error = str(exc)
            log.exception('Hardware alert setup failed')
            self.close()

    def notify(self, alert_id):
        if not self.available:
            return
        try:
            self.queue.put_nowait(alert_id)
        except queue.Full:
            self.error = 'Hardware alert queue is full; an alert could not be signalled.'
            log.error(self.error)

    def _run(self):
        while True:
            self.queue.get()
            try:
                if self.green: self.green.off()
                self.red.on()
                if self.buzzer: self.buzzer.on()
                time.sleep(self.duration)
                self.sent += 1
            except Exception as exc:
                self.error = str(exc)
                self.available = False
                log.exception('Hardware alert failed')
            finally:
                try:
                    if self.buzzer: self.buzzer.off()
                    self.red.off()
                    if self.available and self.green:
                        self.green.on()
                except Exception:
                    self.available = False
                    self.error = 'Could not reset GPIO outputs.'
                    log.exception(self.error)
                self.queue.task_done()

    def close(self):
        for device in reversed(self.devices):
            try:
                device.close()
            except Exception:
                log.exception('Could not close GPIO device')
        self.available = False

    def status(self):
        return {'enabled': self.enabled, 'available': self.available, 'error': self.error,
                'queued': self.queue.qsize(), 'signalled': self.sent}


hardware = HardwareAlerts()
