"""Concept diagrams drawn from a chat answer (ADR 0013).

The model only describes *what* is in a diagram: nodes and labelled edges. The browser decides
where everything goes. Every diagram the model returns is checked against these models before it
is stored, so the frontend can trust the shape (but still renders all text as plain text).
"""

from __future__ import annotations

import re
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_NODES = 12
MAX_EDGES = 20

NodeKind = Literal["concept", "formula", "graph", "text"]

# Expressions for graph nodes: numbers, x, + - * / ^, parentheses and a few functions.
# The frontend evaluates them with its own small parser (never eval), so this is a first gate.
_GRAPH_FUNCTIONS = frozenset({"sin", "cos", "tan", "exp", "log", "ln", "sqrt", "abs", "pi", "e"})
_GRAPH_TOKEN = re.compile(r"\s*(?:([a-z]+)|(\d+(?:\.\d+)?|\.\d+)|([x+\-*/^()]))")


def _check_graph_expression(expression: str) -> str:
    cleaned = expression.strip().lower()
    position = 0
    depth = 0
    while position < len(cleaned):
        match = _GRAPH_TOKEN.match(cleaned, position)
        if match is None or match.end() == position:
            raise ValueError("unsupported character in graph expression")
        word, _number, symbol = match.groups()
        if word is not None and word != "x" and word not in _GRAPH_FUNCTIONS:
            raise ValueError(f"unsupported function {word!r} in graph expression")
        if symbol == "(":
            depth += 1
        elif symbol == ")":
            depth -= 1
            if depth < 0:
                raise ValueError("unbalanced parentheses in graph expression")
        position = match.end()
    if depth != 0:
        raise ValueError("unbalanced parentheses in graph expression")
    if "x" not in cleaned:
        raise ValueError("graph expression must use x")
    return cleaned


class DiagramNode(BaseModel):
    model_config = ConfigDict(extra="ignore")

    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    kind: NodeKind = "concept"
    label: str = Field(default="", max_length=120)
    detail: str | None = Field(default=None, max_length=300)
    latex: str | None = Field(default=None, max_length=300)
    fn: str | None = Field(default=None, max_length=100)
    domain: tuple[float, float] | None = None

    @field_validator("label", "detail", "latex", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def _kind_fields(self) -> Self:
        if self.kind == "formula":
            if not self.latex:
                raise ValueError("formula nodes need latex")
        elif self.kind == "graph":
            if not self.fn:
                raise ValueError("graph nodes need fn")
            self.fn = _check_graph_expression(self.fn)
            low, high = self.domain or (-5.0, 5.0)
            if not (-1000 <= low < high <= 1000):
                raise ValueError("graph domain must be increasing and within ±1000")
            self.domain = (low, high)
        elif not self.label:
            raise ValueError("concept and text nodes need a label")
        return self


class DiagramEdge(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    source: str = Field(alias="from")
    target: str = Field(alias="to")
    label: str = Field(default="", max_length=60)


class Diagram(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = Field(default="", max_length=120)
    nodes: list[DiagramNode] = Field(min_length=2, max_length=MAX_NODES)
    edges: list[DiagramEdge] = Field(default_factory=list, max_length=MAX_EDGES)

    @model_validator(mode="after")
    def _references(self) -> Self:
        ids = [node.id for node in self.nodes]
        if len(set(ids)) != len(ids):
            raise ValueError("node ids must be unique")
        known = set(ids)
        # Drop edges that point at missing nodes or at themselves instead of failing the diagram.
        self.edges = [
            edge
            for edge in self.edges
            if edge.source in known and edge.target in known and edge.source != edge.target
        ]
        return self

    def to_storage(self) -> dict[str, object]:
        """The JSON shape stored on the message and sent to the browser (edges use from/to)."""
        return self.model_dump(mode="json", by_alias=True, exclude_none=True)


class DiagramOut(BaseModel):
    message_id: str
    diagram: dict[str, object]
