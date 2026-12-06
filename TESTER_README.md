# Roth Touchline API Tester

`tester.py` is a standalone script that talks to a Roth Touchline controller the
same way the integration does. Use it to check that a controller works before
installing the integration, or to see what the controller returns when
something looks wrong.

It reuses the integration's protocol code (`xml_parser.py`) for building the
request and parsing the answer, but doesn't need Home Assistant.

## Requirements

- Python 3.11 or newer
- `aiohttp`
- A copy of this repository (the tester loads
  `custom_components/roth_touchline/xml_parser.py` from it)

```bash
pip install -r tester-requirements.txt
```

## Usage

```bash
python tester.py <ip_address> [port] [max_zones]
```

| Argument | Default | Description |
| --- | --- | --- |
| `ip_address` | – | IP address or host name of the controller |
| `port` | 80 | HTTP port |
| `max_zones` | 10 | How many zones to request, starting at `G0` (1–20); 10 means `G0`–`G9` |

Examples:

```bash
python tester.py 192.168.0.104
python tester.py 192.168.0.104 80 12
```

The exit code is 0 when the controller answered with values the integration
would accept (the same check as during setup), and 1 otherwise.

## What it does

1. Opens `http://<ip_address>:<port>/` to check that the controller is reachable.
2. Sends the same XML request and headers as the integration to
   `/cgi-bin/ILRReadValues.cgi`.
3. Prints the response status, headers and the raw XML.
4. Parses the values with the integration's parser and converts temperatures
   (hundredths of a degree) to °C.
5. Lists the zones the integration would create sensors for.

## Example output

```
🏠 Roth Touchline API Tester
==================================================
Target device: 192.168.0.104:80
Max zones: 10

🔗 Testing basic connection to http://192.168.0.104:80...
   ✅ Connected successfully (status 200)

📡 Testing XML API at http://192.168.0.104:80/cgi-bin/ILRReadValues.cgi
📊 Response Status: 200
✅ Response received (1234 characters)

📊 Parsing with integration's XML parser...
✅ Successfully parsed 31 values:
   G0.RaumTemp: 2150 → 21.5°C
   G0.SollTemp: 2200 → 22.0°C
   G0.name: Living Room
   ...

🏠 Extracting zone information...
✅ Found 3 zones:
   Zone G0 (Living Room):
     Current temp: 21.5°C
     Target temp:  22.0°C
   ...

✅ Test completed successfully!
```

## Troubleshooting

**Connection errors or timeouts**

- Check the IP address and that `http://<ip_address>` opens in a browser.
- Make sure the computer is on the same network as the controller and that no
  firewall blocks it.

**"Could not parse the response" or "The response contains no Roth Touchline
values"**

The controller answered in an unexpected format. Copy the *RAW RESPONSE*
section and open an
[issue](https://github.com/mronnlun/home-assistant-roth-touchline/issues) with
it so the parser can be extended.

**"No zones reported"**

The controller answered correctly, but none of the requested zones has
values. Check that rooms are set up on the controller, or raise `max_zones`.
