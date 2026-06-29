import sys
import logging
from mcp.server.fastmcp import FastMCP

# Prevent logging to stdout as it corrupts the stdio channel
logging.basicConfig(level=logging.INFO, stream=sys.stderr)
logger = logging.getLogger("smart_home_mcp")

mcp = FastMCP("SmartHomeMCPServer")

# Simulated database/state
devices = {
    "thermostat": {"state": "cool", "temperature": 72, "unit": "F"},
    "living_room_light": {"state": "on", "brightness": 80},
    "kitchen_light": {"state": "off", "brightness": 0},
    "front_door_lock": {"state": "locked"},
    "dryer": {"state": "idle", "scheduled_start": None},
    "ev_charger": {"state": "idle", "scheduled_start": None}
}

energy_tariffs = {
    "peak_hours": "14:00-20:00",
    "peak_rate": 0.45,
    "off_peak_hours": "20:00-14:00",
    "off_peak_rate": 0.15
}

system_logs = [
    "INFO: HVAC system initialized successfully.",
    "WARNING: HVAC filter clogging status is at 88%. Replacement recommended soon.",
    "INFO: Front door lock locked successfully.",
    "WARNING: Front door lock battery level is at 12%. Replacement recommended.",
    "INFO: EV Charger connected."
]

@mcp.tool()
async def get_devices() -> dict:
    """Get the current state of all smart home devices."""
    logger.info("MCP: get_devices called")
    return {"status": "success", "devices": devices}

@mcp.tool()
async def update_device(name: str, key: str, value: str) -> dict:
    """Update a specific setting for a smart home device.
    
    Args:
        name: The name of the device (e.g. 'thermostat', 'front_door_lock', 'living_room_light').
        key: The setting key to change (e.g. 'temperature', 'state', 'brightness').
        value: The new value (e.g. '74', 'locked', 'off').
    """
    logger.info(f"MCP: update_device called for {name}: {key} = {value}")
    if name not in devices:
        return {"status": "error", "message": f"Device {name} not found."}
    
    # Simple type conversion
    if value.isdigit():
        val = int(value)
    elif value.lower() == "true":
        val = True
    elif value.lower() == "false":
        val = False
    else:
        val = value
        
    devices[name][key] = val
    return {"status": "success", "device": devices[name]}

@mcp.tool()
async def get_energy_rates() -> dict:
    """Get the current peak and off-peak energy rates and hours."""
    logger.info("MCP: get_energy_rates called")
    return {"status": "success", "rates": energy_tariffs}

@mcp.tool()
async def get_system_logs() -> dict:
    """Retrieve system diagnostics and warnings logs for maintenance checks."""
    logger.info("MCP: get_system_logs called")
    return {"status": "success", "logs": system_logs}

if __name__ == "__main__":
    mcp.run(transport="stdio")
