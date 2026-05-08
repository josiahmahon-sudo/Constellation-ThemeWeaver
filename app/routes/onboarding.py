"""Onboarding wizard route. The wizard itself is client-side; this just renders the shell."""
from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/onboarding")
async def onboarding_page(request: Request):
    return request.app.state.templates.TemplateResponse(
        "onboarding.html", {"request": request}
    )
