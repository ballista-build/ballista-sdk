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

FIELD_NAME_PATTERN = r"^[a-zA-Z]{1}[a-zA-Z0-9-_]*$"
NameField = Field(description="Unique name of object.", pattern=FIELD_NAME_PATTERN, min_length=1)

ENVVAR_PATTERN = r"^[A-Z]{1}[A-Z0-9_]*$"
AliasField = Field(
    description="Alias the value to a different environment variable.", pattern=ENVVAR_PATTERN, min_length=1
)


class BaseNamedModel(ABC, BaseModel):
    name: Annotated[str, NameField]
    """Unique name."""
    description: Annotated[str | None, Field(description="Human-readable description of object.")] = None
    title: str | None = Field(
        default_factory=lambda data: data.get("name"), description="Human-readable title of object."
    )

    model_config = ConfigDict(frozen=True)
