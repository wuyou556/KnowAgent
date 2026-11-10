from app.tools.schemas import ToolSpec

class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec):
        if spec.name in self._tools:
            raise ValueError(f"Tool already registered: {spec.name}")
        self._tools[spec.name] = spec

    def get(self, name) -> ToolSpec|None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return sorted(self._tools)

    # bind_tools支持pydantic，openai的Function tool definition，@tool，普通函数
    def to_openai_tools(self) -> list[dict]:
        return [
            {
                "type": "function",
                "function":{
                    "name": spec.name,
                    "description": spec.description,
                    "parameters": spec.args_schema.model_json_schema(),
                },
            }
            for spec in self._tools.values()
        ]