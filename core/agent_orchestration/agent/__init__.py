"""Voice Agent module for DhvaniOS.

High-level agent interface: declare language, prompt, tools, and voice,
then connect the agent into an AgentPipeline.
"""

from core.agent_orchestration.agent.agent import VoiceAgent
from core.agent_orchestration.agent.tool import Tool, tool
from core.agent_orchestration.agent.types import AgentConfig, VoiceSettings

__all__ = [
    "VoiceAgent",
    "AgentConfig",
    "VoiceSettings",
    "Tool",
    "tool",
]
