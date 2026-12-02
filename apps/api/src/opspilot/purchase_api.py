"""Local demo endpoints for proposing and reviewing simulated purchases."""

from contextlib import contextmanager
from typing import Annotated, Iterator
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse

from .delivery import ScopeDenied
from .purchases import (
    PurchaseConflict,
    PurchaseDecision,
    PurchaseDetails,
    PurchaseMissing,
    PurchasePolicyUnavailable,
    PurchaseSnapshot,
    PurchaseStore,
    QuoteRequired,
    purchase_policy,
)

_Actor = Annotated[str, Header(alias="X-OpsPilot-Actor")]
_RequestKey = Annotated[str, Header(alias="Idempotency-Key", pattern=r"^[a-zA-Z0-9_-]{1,100}$")]


@contextmanager
def _purchase_errors() -> Iterator[None]:
    try:
        yield
    except PurchaseMissing:
        raise HTTPException(404, "Simulated purchase proposal not found.") from None
    except ScopeDenied:
        raise HTTPException(403, "This demo identity cannot perform the requested purchase action.") from None
    except PurchaseConflict:
        raise HTTPException(409, "This request conflicts with the saved proposal or review. Refresh and try again.") from None
    except PurchasePolicyUnavailable:
        raise HTTPException(503, "The demo purchase policy is unavailable.") from None


def purchase_router(store: PurchaseStore) -> APIRouter:
    router = APIRouter(prefix="/api/v1/purchases", tags=["Simulated purchases"])

    @router.post("", status_code=202, response_model=PurchaseSnapshot)
    def submit(details: PurchaseDetails, actor: _Actor, key: _RequestKey) -> PurchaseSnapshot | JSONResponse:
        with _purchase_errors():
            try:
                return store.create(actor, key, details)
            except QuoteRequired:
                return JSONResponse(status_code=422, content={
                    "detail": "Include a synthetic quote reference for amounts of SGD 2,000 or more.",
                    "policy": jsonable_encoder(purchase_policy(actor)),
                })

    @router.get("")
    def list_recent(actor: _Actor) -> list[PurchaseSnapshot]:
        with _purchase_errors():
            return store.recent(actor)

    @router.get("/{proposal_id}")
    def read(proposal_id: UUID, actor: _Actor) -> PurchaseSnapshot:
        with _purchase_errors():
            return store.get(actor, str(proposal_id))

    @router.post("/{proposal_id}/decision")
    def decide(proposal_id: UUID, decision: PurchaseDecision, actor: _Actor) -> PurchaseSnapshot:
        if decision.choice == "reject" and decision.reason is None:
            raise HTTPException(422, "Provide a short reason to reject this proposal.")
        with _purchase_errors():
            return store.decide(actor, str(proposal_id), decision)

    return router
