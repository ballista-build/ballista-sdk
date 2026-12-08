from abc import ABC
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class BaseOneOfModel(BaseModel, json_schema_extra={"maxProperties": 1, "minProperties": 1}):
    def which(self) -> str:
        for field_name in self.model_fields_set:
            return field_name

        if self.__pydantic_extra__:
            for field_name in self.__pydantic_extra__:
                return field_name

        raise Exception("BAD")


# TODO: Make a "OneOfField"???


type NameField = Annotated[str, Field(description="Unique name of object.", pattern=r"^[a-z0-9-]+$", min_length=1)]
type AliasField = Annotated[
    str | None, Field(description="Alias the value to a new ENV VAR.", pattern=r"^[A-Z_]+$", min_length=1)
]


class BaseNamedModel(ABC, BaseModel):
    name: NameField
    description: Annotated[str | None, Field(description="Human-readable description of object.")] = None
    title: str | None = Field(
        default_factory=lambda data: data.get("name"), description="Human-readable title of object."
    )

    model_config = ConfigDict(frozen=True)
