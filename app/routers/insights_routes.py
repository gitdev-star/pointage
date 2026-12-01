import os
from datetime import date
from typing import Literal, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.auth.django_auth import get_current_user

ANALYTICS_URL = os.getenv("ANALYTICS_URL", "http://analytics:8010")
SERVICE_KEY = os.environ["SERVICE_INTERNAL_KEY"]

router = APIRouter(prefix="/api/insights", tags=["insights"], dependencies=[Depends(get_current_user)])


class StatusUpdate(BaseModel):
    status: Literal["new", "seen", "resolved", "false_positive"]


async def _analytics(method: str, path: str, **kwargs):
    """Relaie la requête vers le microservice d'analyse (clé de service entre services)."""
    try:
        async with httpx.AsyncClient(base_url=ANALYTICS_URL, timeout=10,
                                     headers={"X-Service-Key": SERVICE_KEY}) as client:
            r = await client.request(method, path, **kwargs)
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="Analytics service unavailable")
    if r.status_code == 404:
        raise HTTPException(status_code=404, detail="Insight not found")
    if r.status_code >= 400:
        raise HTTPException(status_code=502, detail="Analytics service error")
    return r.json()


@router.get("")
async def list_insights(
    on: Optional[date] = Query(None, alias="date"),
    kind: Optional[str] = None,
    severity: Optional[str] = None,
    status: Optional[str] = None,
    limit: int = Query(200, le=1000),
):
    params = {"date": on.isoformat() if on else None, "kind": kind, "severity": severity,
              "status": status, "limit": limit}
    return await _analytics("GET", "/insights", params={k: v for k, v in params.items() if v is not None})


@router.get("/unread-count")
async def unread_count():
    return await _analytics("GET", "/insights/unread-count")


@router.patch("/{insight_id}")
async def update_status(insight_id: int, body: StatusUpdate):
    return await _analytics("PATCH", f"/insights/{insight_id}", json={"status": body.status})
