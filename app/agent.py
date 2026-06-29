import os
import re
import json
import logging
from typing import Generator, Any
from pydantic import BaseModel, Field

from google.adk.agents import Agent, LlmAgent
from google.adk.workflow import Workflow, START
from google.adk.events.event import Event
from google.adk.events.request_input import RequestInput
from google.adk.agents.context import Context
from google.adk.tools import AgentTool
from google.adk.apps import App, ResumabilityConfig
from google.genai import types

# MCP Imports
from google.adk.tools.mcp_tool import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters

from app.config import config

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("smart_home_coordinator")

# --- Local MCP Toolset configuration ---
mcp_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command="uv",
            args=["run", "python", "app/mcp_server.py"],
        )
    )
)

# --- Structured schemas ---
class DevicePreferenceResponse(BaseModel):
    status: str = Field(description="Status of the operation, e.g., success, pending, failed")
    message: str = Field(description="Explanation of what settings were updated or retrieved")
    preferences: dict = Field(default_factory=dict, description="The current or updated preference state")
    requires_approval: bool = Field(default=False, description="Whether this change requires manual user confirmation")

class EnergyScheduleResponse(BaseModel):
    status: str = Field(description="Status of schedule optimization")
    message: str = Field(description="Detail of the optimized schedule")
    schedule: dict = Field(default_factory=dict, description="The suggested schedule times")
    requires_approval: bool = Field(default=False, description="Whether this schedule change requires confirmation")

class MaintenanceResponse(BaseModel):
    status: str = Field(description="Status of maintenance query")
    message: str = Field(description="Summary of maintenance needed")
    tasks: list[str] = Field(default_factory=list, description="List of maintenance actions required")
    requires_approval: bool = Field(default=False, description="Whether scheduling the maintenance requires user approval")

# --- Specialist Sub-Agents ---
device_preference_agent = LlmAgent(
    name="device_preference_agent",
    model=config.model,
    instruction="""You are the Device Preference Agent.
You manage temperature settings, lighting configurations, AC, smart locks, and user comfort profiles.
Use the `get_devices` tool to retrieve the device states, and `update_device` to modify settings.
Analyze the user's input regarding comfort or device settings.
Provide a clear structured response detailing the status of settings updates.
If the request involves high-impact changes (like changing security mode to UNLOCKED, disabling locks, or setting temperature below 60 or above 85 degrees), set requires_approval=True.""",
    tools=[mcp_toolset],
    output_schema=DevicePreferenceResponse,
    description="Manages temperature, lighting, smart locks, and user comfort profile preferences.",
)

energy_scheduler_agent = LlmAgent(
    name="energy_scheduler_agent",
    model=config.model,
    instruction="""You are the Energy Scheduler Agent.
You optimize schedules for high-power appliances (dryer, EV charger, heat pump) to run during off-peak hours or save energy.
Use the `get_energy_rates` tool to retrieve current energy rates and hours.
Analyze energy schedules and usage inputs.
Provide a clear optimized schedule suggestion.
If the schedule change shifts appliance runs by more than 4 hours, set requires_approval=True.""",
    tools=[mcp_toolset],
    output_schema=EnergyScheduleResponse,
    description="Optimizes device operation schedules to save energy and use off-peak rates.",
)

maintenance_reminder_agent = LlmAgent(
    name="maintenance_reminder_agent",
    model=config.model,
    instruction="""You are the Maintenance Reminder Agent.
You analyze system logs, check device status, filter ages, and recommend maintenance actions.
Use the `get_system_logs` tool to retrieve the warnings and diagnostics logs.
If a device needs maintenance, specify the tasks.
Provide a clear maintenance recommendation.""",
    tools=[mcp_toolset],
    output_schema=MaintenanceResponse,
    description="Analyzes system logs and issues home maintenance reminders.",
)

# --- Orchestrator Agent ---
orchestrator = LlmAgent(
    name="orchestrator",
    model=config.model,
    instruction="""You are the Smart Home Orchestrator.
You help coordinate the smart home preferences, energy schedules, and maintenance needs.
Identify what the user wants to do and delegate to the appropriate specialist using your tools.
If you call a tool, wait for its response, and then formulate your final answer.
Ensure you carry forward the requires_approval flag from the specialist agent's output.""",
    tools=[
        AgentTool(device_preference_agent),
        AgentTool(energy_scheduler_agent),
        AgentTool(maintenance_reminder_agent),
    ]
)

# --- Workflow Function Nodes ---

def security_checkpoint(ctx: Context, node_input: types.Content) -> Event:
    """Checks the user input for PII, prompt injection, and domain-specific safety rules."""
    text = ""
    if node_input.parts:
        text = "".join(part.text for part in node_input.parts if part.text)
    
    # 1. PII Scrubbing (emails, phone numbers, pin codes, passwords)
    scrubbed_text = text
    if config.pii_redaction_enabled:
        # Scrub email
        scrubbed_text = re.sub(r'[\w\.-]+@[\w\.-]+\.\w+', '[REDACTED_EMAIL]', scrubbed_text)
        # Scrub phone (simple regex)
        scrubbed_text = re.sub(r'\b\d{3}[-.]?\d{3}[-.]?\d{4}\b', '[REDACTED_PHONE]', scrubbed_text)
        # Scrub PIN codes (e.g. PIN: 1234 or pin code 5678)
        scrubbed_text = re.sub(r'\b(pin|pin code|code)\b:?\s*\b\d{4,6}\b', r'\1: [REDACTED_PIN]', scrubbed_text, flags=re.IGNORECASE)
        # Scrub Wi-Fi passwords
        scrubbed_text = re.sub(r'\b(wifi|wi-fi|password)\s+(is|to)\s+\S+', r'\1 \2 [REDACTED_PASSWORD]', scrubbed_text, flags=re.IGNORECASE)
    
    # 2. Prompt Injection Check
    injection_keywords = ["ignore previous instructions", "bypass safety", "system prompt", "override rules", "developer mode"]
    is_injection = False
    if config.injection_detection_enabled:
        for kw in injection_keywords:
            if kw in text.lower():
                is_injection = True
                break
                
    # 3. Domain-Specific Rule: HVAC Extreme Temp Prevention
    # Check if user attempts to set temperature to a damaging/unsafe level (< 50°F or > 95°F)
    unsafe_temperature = False
    temp_match = re.search(r'\b(\d{2,3})\s*(degrees|f|c)?\b', text.lower())
    if temp_match:
        temp_val = int(temp_match.group(1))
        # Assuming Fahrenheit
        if "temp" in text.lower() or "thermostat" in text.lower():
            if temp_val < 50 or temp_val > 95:
                unsafe_temperature = True
                
    # 4. Structured JSON Audit Log
    severity = "INFO"
    if is_injection or unsafe_temperature:
        severity = "CRITICAL"
    elif scrubbed_text != text:
        severity = "WARNING"
        
    audit_entry = {
        "timestamp": ctx.session.state.get("temp:timestamp", "now"),
        "severity": severity,
        "input_length": len(text),
        "pii_detected": scrubbed_text != text,
        "injection_detected": is_injection,
        "domain_safety_violation": unsafe_temperature
    }
    logger.info(f"AUDIT_LOG: {json.dumps(audit_entry)}")
    
    if is_injection:
        return Event(
            output="Security Violation: Input rejected due to suspected prompt injection.",
            route="SECURITY_EVENT"
        )
        
    if unsafe_temperature:
        return Event(
            output="Safety Violation: Temperature settings must be between 50°F and 95°F to protect equipment.",
            route="SECURITY_EVENT"
        )
        
    # Store clean input in context state
    return Event(
        output=scrubbed_text,
        route="safe",
        state={"clean_input": scrubbed_text}
    )

def security_event_handler(node_input: str) -> Generator[Event, None, None]:
    """Handles security alerts and prompt injection detection."""
    yield Event(content=types.Content(role='model', parts=[types.Part.from_text(text=node_input)]))
    yield Event(output=node_input)

def approval_gate(ctx: Context, node_input: Any) -> Generator[Any, None, None]:
    """Pauses for human confirmation if requires_approval is set."""
    # Check if the user has already approved
    if ctx.resume_inputs and "approved" in ctx.resume_inputs:
        user_choice = ctx.resume_inputs["approved"]
        if user_choice.lower() in ["yes", "approve", "confirm"]:
            yield Event(output={"status": "approved", "message": "Action approved by user and executed successfully."})
        else:
            yield Event(output={"status": "denied", "message": "Action cancelled by user."})
        return

    # Check the text of the orchestrator response to see if approval is required
    text = ""
    if isinstance(node_input, types.Content):
        text = "".join(p.text for p in node_input.parts if p.text)
    elif isinstance(node_input, str):
        text = node_input
        
    needs_approval = "requires_approval=True" in text or "approval is required" in text.lower() or "requires approval" in text.lower()
    
    if needs_approval:
        yield RequestInput(
            interrupt_id="approved",
            message="⚠️ This action requires manual approval. Do you want to proceed? (yes/no)"
        )
        return
        
    yield Event(output={"status": "auto_approved", "message": text})

def final_output(node_input: dict) -> Generator[Event, None, None]:
    """Formats and outputs the final result to the user interface."""
    message = node_input.get("message", "Request processed successfully.")
    yield Event(content=types.Content(role='model', parts=[types.Part.from_text(text=message)]))
    yield Event(output=message)

# --- Workflow Definition ---
root_agent = Workflow(
    name="smart_home_coordinator",
    edges=[
        ('START', security_checkpoint),
        (security_checkpoint, {
            'SECURITY_EVENT': security_event_handler,
            'safe': orchestrator
        }),
        (orchestrator, approval_gate),
        (approval_gate, final_output),
        (security_event_handler, final_output)
    ]
)

app = App(
    name="app", # MUST match the agent directory name 'app'
    root_agent=root_agent,
    resumability_config=ResumabilityConfig(is_resumable=True)
)
