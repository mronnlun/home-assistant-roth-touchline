#!/usr/bin/env python3
"""
Roth Touchline API Tester
Standalone script to test the XML API communication with Roth Touchline devices.

Usage: python tester.py <ip_address> [port] [max_zones]
Example: python tester.py 192.168.0.104
Example: python tester.py 192.168.0.104 80
Example: python tester.py 192.168.0.104 80 10
"""

import asyncio
import importlib.util
from pathlib import Path
import sys
import time

import aiohttp


def _load_protocol_module():
    """Load the integration's protocol module without importing Home Assistant.

    Importing ``custom_components.roth_touchline.xml_parser`` normally would run
    the package ``__init__``, which needs Home Assistant installed.
    """
    path = (
        Path(__file__).parent / "custom_components" / "roth_touchline" / "xml_parser.py"
    )
    spec = importlib.util.spec_from_file_location("roth_touchline_protocol", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # needed for dataclasses
    spec.loader.exec_module(module)
    return module


protocol = _load_protocol_module()
RothTouchlineXMLParser = protocol.RothTouchlineXMLParser


class RothTouchlineTester:
    """Standalone tester for Roth Touchline XML API."""

    def __init__(self, host: str, port: int = 80, max_zones: int = 10):
        """Initialize the tester."""
        self.host = host
        self.port = port
        self.max_zones = max_zones
        self.base_url = f"http://{host}:{port}"
        self.endpoint = protocol.ENDPOINT_PATH
        self.timeout = 10

    async def test_basic_connection(self) -> bool:
        """Test basic HTTP connectivity to the device."""
        print(f"🔗 Testing basic connection to {self.base_url}...")

        try:
            async with aiohttp.ClientSession() as session:
                async with asyncio.timeout(self.timeout):
                    async with session.get(self.base_url) as response:
                        print(
                            f"   ✅ Connected successfully (status {response.status})"
                        )
                        return True
        except TimeoutError:
            print(f"   ❌ Connection timeout after {self.timeout} seconds")
            return False
        except aiohttp.ClientError as err:
            print(f"   ❌ Connection error: {err}")
            return False
        except Exception as err:
            print(f"   ❌ Unexpected error: {err}")
            return False

    async def test_xml_api(self, zones_to_test: list[str] | None = None) -> str | None:
        """Test the XML API with temperature requests."""
        if zones_to_test is None:
            zones_to_test = [f"G{i}" for i in range(self.max_zones)]

        # Create XML request using integration's parser
        request_items = [
            f"{zone}.{item}" for zone in zones_to_test for item in protocol.ZONE_ITEMS
        ]
        request_items.append(protocol.SYSTEM_STATUS_ITEM)

        xml_body = RothTouchlineXMLParser.create_request_xml(request_items)

        print(f"📡 Testing XML API at {self.base_url}{self.endpoint}")
        print("📤 Sending XML request:")
        print(f"   {xml_body}")
        print()

        try:
            async with aiohttp.ClientSession() as session:
                async with asyncio.timeout(self.timeout):
                    async with session.post(
                        f"{self.base_url}{self.endpoint}",
                        data=xml_body,
                        headers=protocol.REQUEST_HEADERS,
                    ) as response:

                        print(f"📊 Response Status: {response.status}")
                        print("📋 Response Headers:")
                        for key, value in response.headers.items():
                            print(f"   {key}: {value}")
                        print()

                        if response.status == 200:
                            response_text = await response.text()
                            print(
                                f"✅ Response received ({len(response_text)} characters)"
                            )
                            return response_text
                        error_text = await response.text()
                        print(f"❌ HTTP Error {response.status}")
                        print(f"Error response: {error_text}")
                        return None

        except TimeoutError:
            print(f"❌ Request timeout after {self.timeout} seconds")
            return None
        except aiohttp.ClientError as err:
            print(f"❌ Request error: {err}")
            return None
        except Exception as err:
            print(f"❌ Unexpected error: {err}")
            return None

    def analyze_response(self, response_text: str) -> bool:
        """Print the response and return True if the integration would accept it."""
        print("🔍 Analyzing XML response...")
        print("=" * 60)
        print("RAW RESPONSE:")
        print(response_text)
        print("=" * 60)
        print()

        # Try to parse using our integration's parser
        print("📊 Parsing with integration's XML parser...")
        try:
            values = RothTouchlineXMLParser.parse_values_response(response_text)
        except protocol.RothTouchlineParseError as err:
            print(f"❌ Could not parse the response: {err}")
            return False

        print(f"✅ Successfully parsed {len(values)} values:")
        for key, value in values.items():
            if key.endswith((".RaumTemp", ".SollTemp")):
                try:
                    print(f"   {key}: {value} → {float(value) / 100.0:.1f}°C")
                except ValueError:
                    print(f"   {key}: {value}")
            else:
                print(f"   {key}: {value}")
        print()

        # The integration accepts a controller whose answer contains zone or
        # system values; anything else is rejected during setup.
        if not any(key.startswith(("G", "R0.")) for key in values):
            print("❌ The response contains no Roth Touchline values")
            return False

        print("🏠 Extracting zone information...")
        zones = RothTouchlineXMLParser.extract_all_zone_data(values, self.max_zones)
        if zones:
            print(f"✅ Found {len(zones)} zones:")
            for zone in zones.values():
                print(f"   Zone {zone.zone_id} ({zone.name}):")
                print(f"     Current temp: {zone.current_temperature}°C")
                print(f"     Target temp:  {zone.target_temperature}°C")
        else:
            print(
                "⚠️  No zones reported. The controller answered, but no room "
                f"G0-G{self.max_zones - 1} has values."
            )
        return True

    async def run_complete_test(self) -> bool:
        """Run the complete test sequence."""
        print("🏠 Roth Touchline API Tester")
        print("=" * 50)
        print(f"Target device: {self.host}:{self.port}")
        print(f"Max zones: {self.max_zones}")
        print(f"Timestamp: {time.strftime('%Y-%m-%d %H:%M:%S')}")
        print()

        # Test basic connection
        if not await self.test_basic_connection():
            print("❌ Cannot proceed - basic connection failed")
            return False

        print()

        # Test XML API
        response = await self.test_xml_api()
        if response is None:
            print("❌ Cannot proceed - XML API request failed")
            return False

        print()

        if not self.analyze_response(response):
            print()
            print("❌ The integration would not accept this controller")
            return False

        print()
        print("✅ Test completed successfully!")
        return True


async def main():
    """Main function to run the tester."""
    if len(sys.argv) < 2:
        print("Usage: python tester.py <ip_address> [port] [max_zones]")
        print("Example: python tester.py 192.168.0.104")
        print("Example: python tester.py 192.168.0.104 80")
        print("Example: python tester.py 192.168.0.104 80 10")
        sys.exit(1)

    host = sys.argv[1]
    port = 80
    max_zones = 10

    if len(sys.argv) >= 3:
        try:
            port = int(sys.argv[2])
        except ValueError:
            print(f"Error: Invalid port number '{sys.argv[2]}'")
            sys.exit(1)

    if len(sys.argv) >= 4:
        try:
            max_zones = int(sys.argv[3])
            if max_zones < 1 or max_zones > 20:
                print(f"Error: max_zones must be between 1 and 20, got {max_zones}")
                sys.exit(1)
        except ValueError:
            print(f"Error: Invalid max_zones number '{sys.argv[3]}'")
            sys.exit(1)

    # Create and run tester
    tester = RothTouchlineTester(host, port, max_zones)

    try:
        success = await tester.run_complete_test()
        sys.exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n⏹️  Test interrupted by user")
        sys.exit(130)
    except Exception as e:
        print(f"\n❌ Unexpected error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
