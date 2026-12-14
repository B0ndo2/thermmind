cat > custom_components/thermmind/const.py <<'EOF'
DOMAIN = "thermmind"
NAME = "ThermMind"
VERSION = "0.1.2"

CONF_ROOM_NAME = "room_name"
CONF_TEMP_SENSOR = "temp_sensor"
CONF_HEATING_CLIMATE = "heating_climate"
CONF_COOLING_CLIMATE = "cooling_climate"
CONF_OUTDOOR_SENSOR = "outdoor_sensor"
CONF_TARGET_TEMP = "target_temp"
CONF_TARGET_TIME = "target_time"
CONF_AREA = "area"
CONF_UPDATE_INTERVAL = "update_interval"
CONF_FALLBACK_OUTDOOR = "fallback_outdoor"
CONF_HUB_OUTDOOR_SENSOR = "hub_outdoor_sensor"

DEFAULT_UPDATE_INTERVAL = 60
DEFAULT_TARGET_TEMP = 21.0
DEFAULT_TARGET_TIME = "07:00"
DEFAULT_AREA = 20.0
DEFAULT_FALLBACK_OUTDOOR = 10.0

EMA_ALPHA = 0.05
STORAGE_VERSION = 1
STORAGE_KEY = f"{DOMAIN}.state"
EOF
