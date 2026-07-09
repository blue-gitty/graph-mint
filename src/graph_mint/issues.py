from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


IssueStage = Literal["validation", "simulation", "assertion", "contract"]
IssueLevel = Literal["error", "warning", "info"]


class Issue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str
    stage: IssueStage
    level: IssueLevel
    message: str
    node_id: str | None = None
    state_key: str | None = None
    edge_id: str | None = None
    contract_id: str | None = None
    scenario_id: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    trace: list[str] = Field(default_factory=list)
    inputs: dict[str, Any] | None = None
    suggestion: str | None = None

    @classmethod
    def validation(cls, **kwargs: Any) -> "Issue":
        return cls(stage="validation", **kwargs)

    @classmethod
    def simulation(cls, **kwargs: Any) -> "Issue":
        return cls(stage="simulation", **kwargs)

    @classmethod
    def assertion(cls, **kwargs: Any) -> "Issue":
        return cls(stage="assertion", **kwargs)

    @classmethod
    def contract(cls, **kwargs: Any) -> "Issue":
        return cls(stage="contract", **kwargs)
