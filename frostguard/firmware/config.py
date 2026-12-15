# FrostGuard device configuration (edit per fridge). Everything here is an example.
UNIT_ID = "walkin-cooler-1"
SITE = "demo-site"
KIND = "walk_in_cooler"
SETPOINT = 2.5          # °C
HYST = 2.0
LIMIT = 4.0             # food-safety limit (coolers 4 °C, freezers -12 °C)
FREEZER = False
WIFI_SSID = "your-wifi"
WIFI_PASS = "your-password"
MQTT_HOST = "192.168.1.10"
MQTT_PORT = 1883
MQTT_USER = None
MQTT_PASS = None
SAMPLE_S = 30
TZ_OFFSET_H = -8        # Pacific time
# pins (ESP32 DevKit v1)
PIN_ONEWIRE = 4         # 2x DS18B20: probe inside + ambient
PIN_DOOR = 13           # reed switch to GND, internal pull-up (1 = open)
PIN_CT = 34             # SCT-013-030 current clamp on the compressor feed (ADC1)
PIN_MAINS = 35          # mains-present sense (5 V adapter via divider); battery keeps us alive
PIN_BUZZER = 25
PIN_LED = 2
CT_AMPS_PER_VOLT = 30.0
