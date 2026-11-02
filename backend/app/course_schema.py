from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


Identifier = Annotated[str, Field(min_length=1, max_length=160, pattern=r"^[\w.-]+$")]
Nonnegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Finite = Annotated[float, Field(allow_inf_nan=False)]


class CourseModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ContentBlock(CourseModel):
    id: Identifier
    type: Literal["text", "callout", "formula", "experiment", "video"]
    text: str = Field(max_length=30000)
    formula: str | None = Field(default=None, max_length=3000)
    title: str | None = Field(default=None, max_length=300)
    audioUrl: str | None = Field(default=None, max_length=2000)
    url: str | None = Field(default=None, max_length=2000)

    @field_validator("audioUrl", "url")
    @classmethod
    def media_url(cls, value):
        if value is None:
            return value
        parsed = urlsplit(value)
        if "\\" in value or any(character.isspace() for character in value):
            raise ValueError("invalid media URL")
        if not ((value.startswith("/") and not value.startswith("//")) or
                (parsed.scheme in {"http", "https"} and parsed.hostname and not parsed.username)):
            raise ValueError("invalid media URL")
        return value

    @model_validator(mode="after")
    def required_media(self):
        if (self.type == "video" and not self.url) or (self.type == "formula" and not self.formula):
            raise ValueError("missing media or formula")
        return self


class CourseSection(CourseModel):
    id: Identifier
    number: str = Field(max_length=40)
    title: str = Field(max_length=300)
    summary: str = Field(max_length=3000)
    minutes: Nonnegative
    blocks: list[ContentBlock] = Field(min_length=1, max_length=200)


class CourseHeader(CourseModel):
    id: Identifier
    subject: str = Field(max_length=300)
    title: str = Field(max_length=300)
    subtitle: str = Field(max_length=300)
    teacher: str = Field(max_length=120)
    category: str = Field(max_length=120)
    disciplineId: str | None = None
    categoryId: str | None = None
    level: str = Field(max_length=120)
    cover: Literal["regression", "statistics", "python"]
    duration: Nonnegative
    points: int = Field(ge=0)
    learners: int = Field(ge=0)
    description: str = Field(max_length=10000)
    goals: list[str] = Field(max_length=100)
    scenes: list[str] = Field(min_length=1, max_length=100)
    sceneLabels: dict[str, str]
    download: bool
    revision: Identifier

    @field_validator("scenes")
    @classmethod
    def scenes_valid(cls, value):
        if len(value) != len(set(value)) or any(
            scene != "gongkai" and not (scene.startswith("banji:") and 6 < len(scene) <= 42)
            for scene in value
        ):
            raise ValueError("invalid scenes")
        return value


class CourseSource(CourseModel):
    title: str = Field(max_length=300)
    page: int = Field(ge=0)


class CourseExperiment(CourseModel):
    id: Identifier
    title: str = Field(max_length=300)
    points: list[tuple[Finite, Finite]] = Field(min_length=1, max_length=2000)
    datasetId: Identifier
    template: str = Field(max_length=30000)


class WordSite(CourseModel):
    snapshotId: str = Field(pattern=r"^ws_[0-9a-f]{64}$")
    entry: str = Field(min_length=1, max_length=500)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    sectionAnchors: dict[str, str] = Field(default_factory=dict)


class InteractiveLesson(CourseModel):
    chapterTitle: str = Field(max_length=300)
    courseTitle: str = Field(max_length=300)
    sourceDocumentId: Identifier
    blocks: list[dict[str, Any]] = Field(max_length=5000)
    prerequisiteBlocks: list[dict[str, Any]] = Field(max_length=5000)
    resources: list[dict[str, Any]] = Field(max_length=1000)
    learningObjectives: list[str] = Field(max_length=100)
    reviewRequired: bool = False
    sectionAnchors: dict[str, str] = Field(default_factory=dict)
    # 已确认的智慧讲解清单随课件发布；学生端按此渲染讲解入口与播放器。
    narrations: list[dict[str, Any]] = Field(default_factory=list, max_length=100)
    wordSite: WordSite | None = None


class PublishedLesson(CourseModel):
    course: CourseHeader
    sections: list[CourseSection] = Field(min_length=1, max_length=100)
    version: Identifier
    source: CourseSource
    experiment: CourseExperiment
    interactive: InteractiveLesson | None = None

    @model_validator(mode="after")
    def unique_positions(self):
        sections = [section.id for section in self.sections]
        blocks = [block.id for section in self.sections for block in section.blocks]
        if len(sections) != len(set(sections)) or len(blocks) != len(set(blocks)):
            raise ValueError("duplicate course positions")
        if self.version != self.course.revision:
            raise ValueError("course version mismatch")
        return self
