"""Tool abstraction for DhvaniOS VoiceAgents (Pipecat-free).

Wraps plain Python functions (sync or async) into provider-agnostic
ToolDefinitions. JSON input schemas are auto-generated from type hints,
with an optional explicit schema override.
"""

from __future__ import annotations

import enum
import functools
import inspect
import json
import types
import typing
from dataclasses import dataclass
from typing import Any, Callable, Optional, Union, get_args, get_origin, overload



@dataclass(frozen=True)
class ToolDefinition:
    """Provider-neutral description of a tool: name, description, JSON schema."""

    name: str
    description: str
    input_schema: dict[str, Any]


_PY_TO_JSON: dict[type, str] = {
    str: "string",
    int: "integer",
    float: "number",
    bool: "boolean",
}


def _annotation_to_schema(annotation: Any) -> dict[str, Any]:
    """Convert a Python type annotation to a JSON schema fragment."""
    if annotation is inspect.Parameter.empty or annotation is None:
        return {"type": "string"}

    origin = get_origin(annotation)

    # Optional[X] -> X
    if origin is Union or origin is types.UnionType:
        args = [a for a in get_args(annotation) if a is not type(None)]
        if len(args) == 1:
            return _annotation_to_schema(args[0])
        return {"type": "string"}

    if isinstance(annotation, type) and issubclass(annotation, enum.Enum):
        return {"type": "string", "enum": [e.value for e in annotation]}

    if origin in (list, tuple, set, frozenset):
        item_args = get_args(annotation)
        items = _annotation_to_schema(item_args[0]) if item_args else {"type": "string"}
        return {"type": "array", "items": items}

    if origin is dict:
        return {"type": "object"}

    if annotation in _PY_TO_JSON:
        return {"type": _PY_TO_JSON[annotation]}

    return {"type": "string"}


class Tool:
    """A callable exposed to the LLM as a tool/function.

    The JSON schema for arguments is derived from the function's type hints:

        @tool(description="Get current weather")
        async def get_weather(location: str, unit: str = "celsius") -> dict:
            ...

    Sync and async functions are both supported; results are serialized to
    JSON strings for the model.
    """

    def __init__(
        self,
        fn: Callable,
        *,
        name: Optional[str] = None,
        description: Optional[str] = None,
        parameters: Optional[dict[str, Any]] = None,
    ):
        self.fn = fn
        self.name = name or getattr(fn, "__name__", "tool")
        doc = inspect.getdoc(fn) or ""
        self.description = description or (doc.strip().split("\n")[0] if doc else f"Call {self.name}")
        self.parameters = parameters  # explicit JSON schema override (properties/required)
        try:
            functools.update_wrapper(self, fn)  # type: ignore[arg-type]
        except (AttributeError, TypeError):
            pass

    @property
    def definition(self) -> ToolDefinition:
        """Build the normalized ToolDefinition for this tool."""
        if self.parameters is not None:
            input_schema: dict[str, Any] = {"type": "object", **self.parameters}
            input_schema.setdefault("properties", {})
            input_schema.setdefault("required", [])
        else:
            input_schema = self._schema_from_signature()
        return ToolDefinition(
            name=self.name,
            description=self.description,
            input_schema=input_schema,
        )

    def _schema_from_signature(self) -> dict[str, Any]:
        sig = inspect.signature(self.fn)
        try:
            # Resolves string annotations (`from __future__ import annotations`).
            hints = typing.get_type_hints(self.fn)
        except Exception:
            hints = {}
        properties: dict[str, Any] = {}
        required: list[str] = []

        for param_name, param in sig.parameters.items():
            if param.kind in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD):
                continue
            if param_name in ("self", "cls"):
                continue
            properties[param_name] = _annotation_to_schema(hints.get(param_name, param.annotation))
            if param.default is inspect.Parameter.empty:
                required.append(param_name)

        schema: dict[str, Any] = {"type": "object", "properties": properties}
        if required:
            schema["required"] = required
        return schema

    async def execute(self, arguments: Union[str, dict[str, Any]]) -> str:
        """Execute the wrapped function with JSON arguments.

        Returns the result serialized as a JSON string (falls back to str()).
        """
        if isinstance(arguments, str):
            args = json.loads(arguments) if arguments.strip() else {}
        else:
            args = dict(arguments or {})

        result = self.fn(**args)
        if inspect.isawaitable(result):
            result = await result

        return self._serialize(result)

    @staticmethod
    def _serialize(result: Any) -> str:
        if isinstance(result, str):
            return result
        try:
            return json.dumps(result, default=str)
        except (TypeError, ValueError):
            return str(result)


@overload
def tool(fn: Callable, *, name: Optional[str] = ..., description: Optional[str] = ..., parameters: Optional[dict[str, Any]] = ...) -> "Tool": ...


@overload
def tool(fn: None = ..., *, name: Optional[str] = ..., description: Optional[str] = ..., parameters: Optional[dict[str, Any]] = ...) -> Callable[[Callable], "Tool"]: ...


def tool(
    fn: Optional[Callable] = None,
    *,
    name: Optional[str] = None,
    description: Optional[str] = None,
    parameters: Optional[dict[str, Any]] = None,
) -> Union[Tool, Callable[[Callable], Tool]]:
    """Convert a function into a Tool.

    Usable directly or as a decorator:

        @tool
        def get_time() -> str: ...

        @tool(name="weather", description="Get weather")
        async def get_weather(location: str) -> dict: ...
    """
    if fn is not None and callable(fn):
        return Tool(fn, name=name, description=description, parameters=parameters)

    def wrapper(f: Callable) -> Tool:
        return Tool(f, name=name, description=description, parameters=parameters)

    return wrapper
