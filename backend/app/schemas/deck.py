from typing import Literal

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class ExtractedTable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rows: list[list[str]] = Field(default_factory=list)


class SlideContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slide_number: int = Field(ge=1)
    text: str = Field(
        default="",
        validation_alias=AliasChoices("text", "content", "slide_text"),
    )
    tables: list[ExtractedTable] = Field(default_factory=list)


class DeckContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_name: str
    file_type: Literal["pdf", "pptx"] | None = None
    metadata: dict[str, str] = Field(default_factory=dict)
    slides: list[SlideContent]
