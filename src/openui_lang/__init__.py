"""Pure-Python OpenUI Lang 1.1 parser, evaluator, prompt generator, and reactive runtime."""

from .coercion import is_element_node, is_loosely_equal, to_boolean, to_js_string, to_number
from .evaluator import EvaluationContext, evaluate, evaluate_root
from .library import (
    ActionDef,
    ComponentDef,
    ComponentGroup,
    FunctionDef,
    Library,
    create_library,
    define_action,
    define_component,
    define_function,
    mark_reactive,
)
from .merge import merge_statements
from .message import ParsedMessage, format_message, parse_message, strip_markers
from .parser import Parser, StreamingParser, create_parser, create_streaming_parser
from .prompt import PromptOptions, generate_system_prompt
from .runtime import MutationEntry, QueryEntry, RendererRuntime
from .serialize import json_to_openui, serialize_to_openui
from .store import StateStore, create_store
from .types import (
    ActionEvent,
    ActionPlan,
    ActionStep,
    ElementNode,
    MutationStatementInfo,
    OpenUIError,
    ParseMeta,
    ParseResult,
    QueryStatementInfo,
    ReactiveBinding,
    ToolProvider,
)
from .validation import parse_structured_rules, validate_field

__all__ = [
    "ActionDef",
    "ActionEvent",
    "ActionPlan",
    "ActionStep",
    "ComponentDef",
    "ComponentGroup",
    "ElementNode",
    "EvaluationContext",
    "FunctionDef",
    "Library",
    "MutationEntry",
    "MutationStatementInfo",
    "OpenUIError",
    "ParseMeta",
    "ParseResult",
    "ParsedMessage",
    "Parser",
    "PromptOptions",
    "QueryEntry",
    "QueryStatementInfo",
    "ReactiveBinding",
    "RendererRuntime",
    "StateStore",
    "StreamingParser",
    "ToolProvider",
    "create_library",
    "create_parser",
    "create_store",
    "create_streaming_parser",
    "define_action",
    "define_component",
    "define_function",
    "evaluate",
    "evaluate_root",
    "format_message",
    "generate_system_prompt",
    "is_element_node",
    "is_loosely_equal",
    "json_to_openui",
    "mark_reactive",
    "merge_statements",
    "parse_message",
    "parse_structured_rules",
    "serialize_to_openui",
    "strip_markers",
    "to_boolean",
    "to_js_string",
    "to_number",
    "validate_field",
]
