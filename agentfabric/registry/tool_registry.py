"""Tool Registry governing every AI-callable tool (only PUBLISHED tools are exposed to agents)."""

from agentfabric.domain import LifecycleStatus, Tool


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> Tool:
        self._tools[tool.name] = tool
        return tool

    def get(self, name: str) -> Tool:
        if name not in self._tools:
            raise KeyError(f"Tool '{name}' not registered")
        return self._tools[name]

    def publish(self, name: str) -> Tool:
        tool = self.get(name)
        updated = tool.model_copy(update={"lifecycle_status": LifecycleStatus.PUBLISHED})
        self._tools[name] = updated
        return updated

    def disable(self, name: str) -> Tool:
        tool = self.get(name)
        updated = tool.model_copy(update={"lifecycle_status": LifecycleStatus.DISABLED})
        self._tools[name] = updated
        return updated

    def list_callable_tools(self) -> list[Tool]:
        """Returns ONLY PUBLISHED tools — DRAFT/REVIEW/DISABLED tools are invisible to AI agents."""
        return [t for t in self._tools.values() if t.lifecycle_status == LifecycleStatus.PUBLISHED]

    def list_all(self) -> list[Tool]:
        return list(self._tools.values())
