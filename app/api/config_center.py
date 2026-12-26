"""Configuration Center, Dual-Review Publishing, Diff, Rollback & Task 1 Export API (AC #4 & AC #5)."""

from __future__ import annotations

import datetime
import json
import uuid

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.schemas.contracts import (
    ConfigDiffResponse,
    ConfigDomain,
    ConfigRevisionDTO,
    CreateConfigDraftRequest,
    ReviewDecisionRequest,
    RollbackConfigRequest,
    Task1ConfigSyncPayload,
)
from app.security.auth import AppError, StaffPrincipal, StaffRole, require_staff, require_staff_roles

router = APIRouter(prefix="/config", tags=["Configuration Center & Dual-Review Workflow"])


@router.get("/export/task1", response_model=Task1ConfigSyncPayload)
async def export_config_for_task1(
    request: Request,
    _principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> Task1ConfigSyncPayload:
    """Export active published configuration bundle for Task 1 Recruiting Agent (Contract v1, AC #5).

    Every collection field with `llm_visible = false` is explicitly flagged with
    `forbid_llm = true`, `send_to_llm = false`, `llm_policy = "FORBID_LLM"`,
    and listed in `llm_guardrails.forbidden_llm_fields`.
    """
    return await request.app.state.config_service.build_task1_sync_payload(session)


@router.get("/revisions", response_model=list[ConfigRevisionDTO])
async def list_all_revisions(
    request: Request,
    domain: ConfigDomain | None = Query(default=None),
    scope_key: str | None = Query(default=None),
    status: str | None = Query(default=None),
    _principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> list[ConfigRevisionDTO]:
    return await request.app.state.config_service.list_revisions(
        session,
        domain=domain,
        scope_key=scope_key,
        status=status,
    )


@router.get("/{domain}/published", response_model=ConfigRevisionDTO)
async def get_published_config(
    domain: ConfigDomain,
    request: Request,
    scope_key: str = Query(default="global"),
    _principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> ConfigRevisionDTO:
    return await request.app.state.config_service.get_published(session, domain, scope_key=scope_key)


@router.get("/{domain}/revisions", response_model=list[ConfigRevisionDTO])
async def list_domain_revisions(
    domain: ConfigDomain,
    request: Request,
    scope_key: str | None = Query(default=None),
    status: str | None = Query(default=None),
    _principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> list[ConfigRevisionDTO]:
    return await request.app.state.config_service.list_revisions(
        session,
        domain=domain,
        scope_key=scope_key,
        status=status,
    )


@router.post("/{domain}/drafts", response_model=ConfigRevisionDTO, status_code=201)
async def create_config_draft(
    domain: ConfigDomain,
    body: CreateConfigDraftRequest,
    request: Request,
    principal: StaffPrincipal = Depends(require_staff_roles(StaffRole.ADMIN, StaffRole.OPS)),
    session: AsyncSession = Depends(get_db),
) -> ConfigRevisionDTO:
    """Create a new configuration draft (optionally submitting it immediately for second-person review)."""
    rev = await request.app.state.config_service.create_draft(
        session,
        domain=domain,
        scope_key=body.scope_key,
        payload=body.payload,
        change_summary=body.change_summary,
        author=principal,
        submit_immediately=body.submit_immediately,
    )
    await session.commit()
    return rev


@router.post("/revisions/{revision_id}/submit", response_model=ConfigRevisionDTO)
async def submit_revision_for_review(
    revision_id: str,
    request: Request,
    principal: StaffPrincipal = Depends(require_staff_roles(StaffRole.ADMIN, StaffRole.OPS)),
    session: AsyncSession = Depends(get_db),
) -> ConfigRevisionDTO:
    rev = await request.app.state.config_service.submit_for_review(
        session,
        revision_id=revision_id,
        actor=principal,
    )
    await session.commit()
    return rev


@router.post("/revisions/{revision_id}/review", response_model=ConfigRevisionDTO)
async def review_config_revision(
    revision_id: str,
    body: ReviewDecisionRequest,
    request: Request,
    principal: StaffPrincipal = Depends(require_staff_roles(StaffRole.ADMIN, StaffRole.OPS)),
    session: AsyncSession = Depends(get_db),
) -> ConfigRevisionDTO:
    """Second-person review & publish (strictly forbids `reviewer_id == author_id` -> 403)."""
    rev = await request.app.state.config_service.review_revision(
        session,
        revision_id=revision_id,
        reviewer=principal,
        decision=body.decision,
        comment=body.comment,
    )
    await session.commit()
    return rev


@router.get("/{domain}/diff", response_model=ConfigDiffResponse)
async def diff_config_versions(
    domain: ConfigDomain,
    request: Request,
    base_version: int = Query(..., ge=1),
    target_version: int = Query(..., ge=1),
    scope_key: str = Query(default="global"),
    _principal: StaffPrincipal = Depends(require_staff),
    session: AsyncSession = Depends(get_db),
) -> ConfigDiffResponse:
    return await request.app.state.config_service.diff_revisions(
        session,
        domain=domain,
        scope_key=scope_key,
        base_version=base_version,
        target_version=target_version,
    )


@router.post("/{domain}/rollback", response_model=ConfigRevisionDTO)
async def rollback_config_domain(
    domain: ConfigDomain,
    body: RollbackConfigRequest,
    request: Request,
    principal: StaffPrincipal = Depends(require_staff_roles(StaffRole.ADMIN, StaffRole.OPS)),
    session: AsyncSession = Depends(get_db),
) -> ConfigRevisionDTO:
    """One-click rollback to any previously approved & published version (emits signed Task 1 webhook)."""
    rev = await request.app.state.config_service.rollback_to_version(
        session,
        domain=domain,
        scope_key=body.scope_key,
        target_version=body.target_version,
        actor=principal,
        reason=body.reason,
    )
    await session.commit()
    return rev


@router.post("/policy-kb/upload", response_model=ConfigRevisionDTO, status_code=201)
async def upload_policy_kb_file(
    request: Request,
    city: str = Form(...),
    kb_version: str = Form(...),
    title: str = Form(...),
    category: str = Form(default="policy"),
    source_citation: str = Form(...),
    effective_date: str = Form(default=datetime.date.today().isoformat()),
    change_summary: str = Form(default="上传城市政策知识库文档草稿"),
    submit_immediately: bool = Form(default=True),
    file: UploadFile = File(...),
    principal: StaffPrincipal = Depends(require_staff_roles(StaffRole.ADMIN, StaffRole.OPS)),
    session: AsyncSession = Depends(get_db),
) -> ConfigRevisionDTO:
    """Upload a Markdown/Text/JSON policy document for a city, creating a versioned draft for dual review."""
    raw = await file.read()
    if not raw or len(raw) > 2 * 1024 * 1024:
        raise AppError(400, "INVALID_FILE_SIZE", "Policy document must be non-empty and under 2MB.")
    try:
        text_content = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise AppError(400, "INVALID_ENCODING", "Policy document must be UTF-8 encoded.") from exc

    city_clean = city.strip().lower()
    existing_docs: list[dict] = []
    try:
        current = await request.app.state.config_service.get_published(session, "policy_kb", scope_key=city_clean)
        existing_docs = list(current.payload.get("documents", []))
    except AppError:
        existing_docs = []

    if file.filename and file.filename.lower().endswith(".json"):
        try:
            parsed_json = json.loads(text_content)
            if isinstance(parsed_json, dict) and "documents" in parsed_json:
                new_docs = parsed_json["documents"]
            else:
                new_docs = existing_docs + [
                    {
                        "doc_id": f"kb_{city_clean}_{uuid.uuid4().hex[:8]}",
                        "city": city_clean,
                        "kb_version": kb_version,
                        "title": title,
                        "category": category,
                        "effective_date": effective_date,
                        "source_citation": source_citation,
                        "content_markdown": text_content,
                        "active": True,
                    }
                ]
        except json.JSONDecodeError as exc:
            raise AppError(400, "INVALID_JSON_FILE", "Uploaded JSON policy file is malformed.") from exc
    else:
        new_docs = existing_docs + [
            {
                "doc_id": f"kb_{city_clean}_{uuid.uuid4().hex[:8]}",
                "city": city_clean,
                "kb_version": kb_version,
                "title": title,
                "category": category,
                "effective_date": effective_date,
                "source_citation": source_citation,
                "content_markdown": text_content,
                "active": True,
            }
        ]

    rev = await request.app.state.config_service.create_draft(
        session,
        domain="policy_kb",
        scope_key=city_clean,
        payload={"city": city_clean, "documents": new_docs},
        change_summary=change_summary,
        author=principal,
        submit_immediately=submit_immediately,
    )
    await session.commit()
    return rev
