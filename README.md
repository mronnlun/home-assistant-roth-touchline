# Roth Touchline Temperature Logger for Home Assistant

A read-only custom integration that records room temperatures and setpoints from
**Roth Touchline (classic series)** floor-heating controllers. It polls the
controller over your local network and never changes any settings on it.

## Features

- Current and target temperature for every room (zone) on the controller
- A *Last seen* sensor per room that shows when the room last reported values
- One device per room, named after the room configured on the controller
- Rooms added on the controller later appear automatically
- Several controllers can be added side by side
- Polling interval and number of zones can be changed at any time; the
  controller address can be changed without losing history
- All values come from one HTTP request per poll

## Requirements

- Home Assistant **2026.9.0** or newer
- A Roth Touchline controller reachable from Home Assistant over HTTP
  (port 80 by default). No account or password is needed.

## Installation

### HACS (recommended)

1. In HACS, open the menu in the top right corner and choose
   **Custom repositories**.
2. Add `https://github.com/mronnlun/home-assistant-roth-touchline` with the
   category **Integration**.
3. Search for **Roth Touchline**, install it and restart Home Assistant.

### Manual

1. Download `roth_touchline.zip` from the
   [latest release](https://github.com/mronnlun/home-assistant-roth-touchline/releases/latest).
2. Extract it into `config/custom_components/roth_touchline/` so that
   `manifest.json` ends up directly in that folder.
3. Restart Home Assistant.

## Configuration

1. Go to **Settings → Devices & services → Add integration** and search for
   **Roth Touchline**.
2. Fill in:

   | Field | Default | Description |
   | --- | --- | --- |
   | Host | – | IP address or host name of the controller |
   | Port | 80 | HTTP port of the controller |
   | Maximum number of zones | 10 | How many zones to poll, starting at `G0` (1–20). The default polls `G0`–`G9`. Zones that don't report are ignored. |
   | Update interval (seconds) | 300 | How often values are read (30–3600) |

The integration checks that the host answers like a Touchline controller before
it is added. The same controller (host and port) can only be added once.

### Changing settings later

- **Polling settings:** open the integration and choose **Configure** to change
  the number of zones or the update interval. The integration reloads with the
  new values.
- **Controller address:** if the controller gets a new IP address, open the
  integration's menu (⋮) and choose **Reconfigure**. Entities, entity IDs and
  their history are kept.

### Choosing an update interval

| Interval | Suited for |
| --- | --- |
| 30–60 s | Watching temperatures closely |
| 300 s (default) | Everyday logging with little network traffic |
| 600–1800 s | Long-term trends |

Room temperatures change slowly, so short intervals mainly add database rows.

## Entities

Each room becomes a device called **Roth Touchline &lt;room name&gt;** with three
sensors. For a room named *Living room* on a new installation:

| Entity | Description |
| --- | --- |
| `sensor.roth_touchline_living_room_current_temperature` | Measured room temperature (°C), from `RaumTemp` |
| `sensor.roth_touchline_living_room_target_temperature` | Setpoint (°C), from `SollTemp` |
| `sensor.roth_touchline_living_room_last_seen` | When the controller last reported values for this room |

Rooms without a name on the controller are called *Zone G0*, *Zone G1* and so on.
If a room is renamed on the controller, its device and sensor names follow (a
name you gave the device yourself is kept). Entity IDs are created once and
don't change.

Every sensor also has two attributes: `zone_id` (for example `G0`) and
`zone_name`.

### Availability

- If the controller can't be reached, the temperature sensors become
  *unavailable*. *Last seen* stays available and keeps showing the last
  contact, so you can see how long a room has been silent. This is kept in
  memory: after a restart or reload, a room that is still silent shows as
  unavailable until it reports again.
- If the controller stops reporting one room, only that room's temperature
  sensors become unavailable.
- A room that hasn't reported since Home Assistant started (or the
  integration was reloaded) can be deleted from its device page. Lower
  *Maximum number of zones* first if the room is within the polled range.

### History and statistics

The temperature sensors have the *measurement* state class, so Home Assistant
keeps long-term statistics for them. Their recorded state only changes when the
value changes, not on every poll. The *Last seen* sensor changes on every successful poll; exclude
it from the recorder if you don't need it.

## Example automation

```yaml
automation:
  - alias: "Bedroom too cold"
    triggers:
      - trigger: numeric_state
        entity_id: sensor.roth_touchline_bedroom_current_temperature
        below: 18  # in the sensor's unit: °C, or °F on an imperial system
    actions:
      - action: notify.mobile_app_phone
        data:
          message: >-
            Bedroom is
            {{ states('sensor.roth_touchline_bedroom_current_temperature', with_unit=True) }}
```

## Troubleshooting

**"Failed to connect" during setup**

- Check the IP address and port, and that the controller's web interface opens
  in a browser (`http://<controller-ip>`).
- Run the [standalone tester](TESTER_README.md) from a computer on the same
  network. It shows exactly what the controller returns.

**Rooms or sensors are missing**

- Raise *Maximum number of zones* under **Configure** if the controller has
  more rooms than the current setting. With 10, zones `G0` to `G9` are polled.
- Rooms that report no values at all are skipped.

**Debug logging**

Add this to `configuration.yaml` and restart, or use **Enable debug logging**
on the integration page:

```yaml
logger:
  logs:
    custom_components.roth_touchline: debug
```

The debug log includes the start of every response that the controller
returned successfully, and the reason for every failed poll.

## How it works

The integration sends one HTTP `POST` per poll to
`http://<controller>/cgi-bin/ILRReadValues.cgi` with an XML body listing the
values it wants:

```xml
<body>
  <item_list>
    <i><n>G0.RaumTemp</n></i>
    <i><n>G0.SollTemp</n></i>
    <i><n>G0.name</n></i>
    <!-- … the same three items for each further zone -->
    <i><n>R0.SystemStatus</n></i>
  </item_list>
</body>
```

The controller answers with `<i><n>name</n><v>value</v></i>` items (the long
form `<item><name/><value/></item>` is also accepted). Temperatures are reported
in hundredths of a degree Celsius, so `2150` means 21.5 °C.

The controller's web server expects the headers its own SpiderControl client
sends, including `User-Agent: SpiderControl/1.0 (iniNet-Solutions GmbH)`. The
full set is defined in
[`xml_parser.py`](custom_components/roth_touchline/xml_parser.py).

`R0.SystemStatus` is not used for any sensor. It is requested so that a
controller without any reporting zones still gives a valid answer, and during
setup it helps recognise a Touchline controller.

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for the
development setup, checks and the release process.

## License

MIT, see [LICENSE](LICENSE).

## Support

Please report problems in the
[issue tracker](https://github.com/mronnlun/home-assistant-roth-touchline/issues).
Include your Home Assistant version, the integration version and, if possible,
the tester output or a debug log.
