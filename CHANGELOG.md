# Changelog

## 0.1.28

### Added
- Integration icon under Devices & services (Home Assistant 2026.3 or later).
- Suggest-only `sensor.thermmind_suggested_setpoint`, with priority rooms and limits in the options.
- Legend and time axis on the temperature graphs.
- Model tests and this changelog.

### Changed
- Recommended start is only calculated while the thermostat is set below the room target.
- Learning now uses whole heating, cooling and idle runs instead of single sensor steps. Existing values are kept as a starting point, and the rooms relearn.
- Once the start time arrives, it is held until the setpoint is raised or the target time passes.

## 0.1.27
- Panel header stays in place, and new releases no longer load a cached panel script.

## 0.1.26
- Fixed the hub options form, target time parsing, missing graph data, cooling read as heating, and clearing optional entities.
- Improved learning, start time calculation and saving of learned data.
- Fixed the menu button and phone layout, and added the learning badge.
