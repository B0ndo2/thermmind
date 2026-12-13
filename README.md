# ThermMind for Home Assistant

Self-learning per-room thermal model.

Learns heat loss (outdoor-dependent), heating gain, and cooling gain from live
temperature + thermostat state, then exposes:

- sensor.<room>_heat_loss_rate / heat_gain_rate / cool_loss_rate / cool_gain_rate (°C/h)
- sensor.<room>_net_rate (°C/h, signed)
- sensor.<room>_minutes_to_reach (min)
- sensor.<room>_predicted_temp_at_target (°C)
- sensor.<room>_recommended_start (timestamp)

## Install
1. Copy `custom_components/thermmind/` into `config/custom_components/`.
2. Restart Home Assistant.
3. Settings → Devices & Services → Add Integration → ThermMind.
4. Open the integration → Add room. Pick sensors and thermostats; no YAML.
