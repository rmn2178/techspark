"""Core compatibility helpers supporting both Pydantic v1 and v2.

Inputs/Outputs: Base StrictModel class and model serialization helpers.
Conventions: extra='forbid' enforced on all API and domain schemas.
"""

from __future__ import annotations

from typing import Any, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

PYDANTIC_V2 = hasattr(BaseModel, "model_validate")

if PYDANTIC_V2:
    from pydantic import ConfigDict


class StrictModel(BaseModel):
    """Base Pydantic model rejecting unknown fields in both v1 and v2."""

    if PYDANTIC_V2:
        model_config = ConfigDict(extra="forbid", populate_by_name=True)
    else:

        class Config:
            extra = "forbid"
            allow_population_by_field_name = True


def model_to_dict(model: BaseModel) -> dict[str, Any]:
    """Serialize a Pydantic model to a plain dictionary across v1/v2."""
    if hasattr(model, "model_dump"):
        return dict(model.model_dump())
    return dict(model.dict())


def model_from_dict(cls: type[T], data: dict[str, Any]) -> T:
    """Validate and instantiate a Pydantic model from a dict across v1/v2."""
    if hasattr(cls, "model_validate"):
        return cls.model_validate(data)  # type: ignore[attr-defined,no-any-return]
    return cls.parse_obj(data)
