"""
Registry of MCP literature database providers (extensible).

Add a new provider here + a search client in ``maya-papers`` to support another source.
"""

from __future__ import annotations

import os
from typing import Any, Literal, TypedDict

from maya import config


class ProviderFieldSpec(TypedDict, total=False):
    key: str
    label: str
    field_type: Literal["url", "password", "text"]
    default: str
    required: bool
    secret: bool
    placeholder: str
    help_text: str


class ProviderSpec(TypedDict, total=False):
    id: str
    label: str
    description: str
    fields: list[ProviderFieldSpec]
    recommended: bool


MCP_DATABASE_PROVIDERS: list[ProviderSpec] = [
    {
        "id": "openalex",
        "label": "OpenAlex",
        "recommended": True,
        "description": (
            "Open catalog of scholarly works. Optional API key for authenticated access; "
            "add contact email for the polite pool when no key is set."
        ),
        "fields": [
            {
                "key": "api_url",
                "label": "API base URL",
                "field_type": "url",
                "default": "https://api.openalex.org",
                "required": True,
                "placeholder": "https://api.openalex.org",
            },
            {
                "key": "api_key",
                "label": "API key",
                "field_type": "password",
                "default": "",
                "required": False,
                "secret": True,
                "placeholder": "Paste key only — not a curl command",
                "help_text": "Use the key value only (e.g. abc123…), not curl or a full URL.",
            },
            {
                "key": "mailto",
                "label": "Contact email",
                "field_type": "text",
                "default": "",
                "required": False,
                "placeholder": "you@example.com — optional polite pool",
            },
        ],
    },
    {
        "id": "arxiv",
        "label": "arXiv",
        "description": "Open preprint search (Atom export API). No API key required.",
        "fields": [
            {
                "key": "api_url",
                "label": "API URL",
                "field_type": "url",
                "default": "https://export.arxiv.org/api/query",
                "required": True,
                "placeholder": "https://export.arxiv.org/api/query",
            },
        ],
    },
    {
        "id": "semantic_scholar",
        "label": "Semantic Scholar",
        "description": (
            "CS/AI metadata and abstracts. With an API key: 1 request/second, up to 100 "
            "papers per search. Paste your key below or configure it in the server environment."
        ),
        "fields": [
            {
                "key": "api_url",
                "label": "API base URL",
                "field_type": "url",
                "default": "https://api.semanticscholar.org/graph/v1",
                "required": True,
                "placeholder": "https://api.semanticscholar.org/graph/v1",
            },
            {
                "key": "api_key",
                "label": "API key",
                "field_type": "password",
                "default": "",
                "required": False,
                "secret": True,
                "placeholder": "Optional — x-api-key header",
            },
        ],
    },
]


def provider_by_id(provider_id: str) -> ProviderSpec | None:
    for spec in MCP_DATABASE_PROVIDERS:
        if spec["id"] == provider_id:
            return spec
    return None


def default_api_url(provider_id: str) -> str:
    """The provider's official endpoint."""

    spec = provider_by_id(provider_id)
    for field in (spec or {}).get("fields") or []:
        if field["key"] == "api_url":
            return field.get("default", "")
    return ""


def default_provider_config(spec: ProviderSpec) -> dict[str, Any]:
    cfg: dict[str, Any] = {"enabled": spec["id"] == "openalex"}
    for field in spec.get("fields") or []:
        cfg[field["key"]] = field.get("default", "")
    return cfg


def default_mcp_settings() -> dict[str, Any]:
    return {
        "version": 1,
        "unpaywall_email": (
            ""
            if config.client_credentials_only()
            else (os.environ.get("UNPAYWALL_EMAIL") or "").strip()
        ),
        "providers": {spec["id"]: default_provider_config(spec) for spec in MCP_DATABASE_PROVIDERS},
    }
