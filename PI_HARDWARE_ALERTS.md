# Raspberry Pi alert indicator

The Pi backend can drive a buzzer and RGB LED for each newly saved alert, including an explicitly simulated alert. Suppressed detections and duplicate event submissions do not create another signal. GPIO is disabled unless configured; the API continues recording alerts if GPIO setup fails. The `/api/hardware/status` endpoint reports configuration, errors, queued signals and completed pulses. Pulses are queued in memory (maximum 256), so a restart or a full queue can lose signals. Check status and backend logs; this is not a safety-rated alarm.

The implementation supports an **active buzzer** through an appropriate driver and RGB LED via separate current-limiting resistors. Before wiring, identify the buzzer voltage/current and whether it is active, the RGB LED common anode/cathode type, and the available resistors and transistor/driver. Do not connect an unknown buzzer or 5 V circuit directly to a Pi GPIO pin. Power off before wiring. Physical wiring and pin selection must match the actual components.

After the circuit has been verified, install `gpiozero` and `lgpio` in the Pi venv, then in the same terminal used to start `pi_backend.py` set the following to the **actual verified BCM pin numbers** (not physical header numbers):

```bash
export GPIOZERO_PIN_FACTORY=lgpio
export OCTAVISION_HARDWARE_ENABLED=1
export OCTAVISION_GPIO_BUZZER=BUZZER_BCM
export OCTAVISION_GPIO_RED=RED_BCM
export OCTAVISION_GPIO_GREEN=GREEN_BCM
export OCTAVISION_GPIO_BLUE=BLUE_BCM
export OCTAVISION_BUZZER_ACTIVE_HIGH=1
export OCTAVISION_LED_ACTIVE_HIGH=1
export OCTAVISION_BUZZER_SECONDS=0.5
python pi_backend.py
```

The four pin placeholders must be replaced by distinct BCM numbers. Only the red pin is required: omit the buzzer, green and blue variables when those components are not connected. Never leave an old GPIO variable set for an unconnected output. With red only, the indicator stays off between alerts. Set the LED polarity to `0` only if the verified circuit needs active-low control. Set buzzer polarity to `0` only if its verified driver is active-low. If connected, green indicates the GPIO service has started; red and any connected buzzer activate for each queued alert. Blue is reserved. Check `/api/hardware/status` and run one deliberate simulated alert to verify the complete circuit. An active green LED does not prove the camera, model, network, or storage is working. To return to the laptop-only setup, disable the variables or use a fresh terminal. No photos or database files are moved by these settings.
