"""The agent panel's server side: an AI agent working with the open project, over the Agent Client Protocol.

    acp.py       the JSON-RPC connection to the agent's process
    session.py   the session and its conversation, which every module's panel draws
    registry.py  the agents to pick from, the MCP servers to give them, the user's choices (agent.json)
"""
from .session import AgentHost

__all__ = ["AgentHost"]
