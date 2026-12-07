"""Typed MCP response contracts and bounded tool arguments."""
from typing import Annotated, Literal

from pydantic import BaseModel, Field

Query = Annotated[str, Field(max_length=240, description="Tool name, capability, or a common English or Chinese search term.")]
Task = Annotated[str, Field(min_length=1, max_length=600, description="Task to perform in English or Chinese.")]
Name = Annotated[str, Field(min_length=1, max_length=180, description="Exact formal name or exact archived alias.")]
ToolId = Annotated[str, Field(pattern=r"^mcp-[a-f0-9]{24}$", description="Stable Atlas tool ID from search results.")]
Category = Annotated[str, Field(min_length=1, max_length=60, description="Formal English or Chinese main category label.")]
Connection = Annotated[str, Field(min_length=1, max_length=50, description="Connection facet, such as remote, stdio, or unknown.")]
Auth = Annotated[str, Field(min_length=1, max_length=50, description="Authentication facet, such as oauth, api_key, no_auth, or unknown.")]
Pricing = Annotated[str, Field(min_length=1, max_length=50, description="Cost facet: known_free, paid_required, trial_recorded, terms_recorded, or unknown.")]
PageSize = Annotated[int, Field(ge=1, le=50, strict=True, description="Maximum results to return on this page.")]
Offset = Annotated[int, Field(ge=0, le=10000, strict=True, description="Zero-based result offset.")]
RecLimit = Annotated[int, Field(ge=1, le=20, strict=True, description="Maximum number of task-relevant recommendations.")]
ToolIds = Annotated[list[ToolId], Field(max_length=5)]
Names = Annotated[list[Name], Field(max_length=5)]


class ToolReference(BaseModel):
    tool_id: str
    name: str


class Issue(BaseModel):
    code: str
    message: str
    suggestions: list[str] = Field(default_factory=list)
    candidates: list[ToolReference] = Field(default_factory=list)


class Response(BaseModel):
    dataset_version: str
    ok: bool = True
    error: Issue | None = None


class Match(ToolReference):
    summary: str
    category: str
    category_zh: str
    connection_types: list[str]
    auth_status: str
    pricing_status: str
    source_count: int
    source_urls: list[str]
    match_reason: list[str]


class SearchResponse(Response):
    total_matches: int = 0
    returned_count: int = 0
    applied_filters: dict[str, str] = Field(default_factory=dict)
    offset: int = 0
    next_offset: int | None = None
    results: list[Match] = Field(default_factory=list)


class RecommendedMatch(Match):
    relevance_score: int


class RecommendResponse(Response):
    total_matches: int = 0
    returned_count: int = 0
    applied_filters: dict[str, str] = Field(default_factory=dict)
    results: list[RecommendedMatch] = Field(default_factory=list)
    insufficient_results: bool = False
    suggestions: list[str] = Field(default_factory=list)
    ranking_basis: str | None = None


class ArchivedField(BaseModel):
    state: Literal["recorded", "not_collected", "not_detected", "not_provided", "conflict", "unverified"]
    value: str | None = None
    source_label: str | None = None
    evidence_note: str | None = None


class SourceDetail(BaseModel):
    platform: str
    url: str
    original_name: str
    source_record_id: str
    collected_at_utc: str
    original_category: ArchivedField
    archived_description: ArchivedField
    documentation_url: str | None
    documentation_state: ArchivedField
    repository_url: str | None
    repository_key: str | None
    license: ArchivedField
    license_source_label: str
    installation: ArchivedField
    connection_evidence: ArchivedField
    configuration_auth_field_names: ArchivedField
    repository_subpath: str | None
    tool_count_reported: int | float | None
    identity_evidence: ArchivedField
    evidence: dict[str, str | int | None]


class Enrichment(BaseModel):
    version: str
    label: str
    label_zh: str
    state: Literal["reviewed", "pending"]
    archive_profile_id: int
    source_url: str
    evidence: str
    registry_url: str | None
    workbook: str
    worksheet: str
    row: int


class ToolDetail(ToolReference):
    aliases: list[str]
    summary: str
    category: str
    category_zh: str
    category_basis: ArchivedField
    classification_version: str
    enriched_category: Enrichment | None
    tags: list[str]
    connection_types: list[str]
    connection_status: str
    connection_label_original: str
    connection_basis: ArchivedField
    auth_status: str
    auth_methods: list[str]
    pricing_status: str
    repository_url: str | None
    license: ArchivedField
    official_documentation_url: str | None
    pricing_evidence_url: str | None
    trial_evidence_url: str | None
    official_review_date: str | None
    official_fields: dict[str, ArchivedField]
    recorded_installation: ArchivedField
    configuration_examples: ArchivedField
    identity_status: str
    confirmed_project_id: str | None
    collected_at_utc: list[str]
    evidence: dict[str, str | int]
    sources: list[SourceDetail]


class DetailResponse(Response):
    tool: ToolDetail | None = None


class ComparisonEntry(ToolReference):
    summary: str
    category: str
    category_zh: str
    enriched_category: Enrichment | None
    connection_types: list[str]
    connection_status: str
    connection_label_original: str
    auth_status: str
    authentication: ArchivedField
    auth_methods: list[str]
    pricing_status: str
    pricing: ArchivedField
    pricing_evidence_url: str | None
    conditional_trial: ArchivedField
    trial_evidence_url: str | None
    recorded_installation: ArchivedField
    official_setup: ArchivedField
    configuration_examples: ArchivedField
    license: ArchivedField
    official_documentation_url: str | None
    repository_url: str | None
    official_review_date: str | None
    collected_at_utc: list[str]
    source_count: int
    sources: list[SourceDetail]
    information_coverage: dict[str, str]


class CompareResponse(Response):
    tools: list[ComparisonEntry] = Field(default_factory=list)
    comparison_basis: str | None = None
