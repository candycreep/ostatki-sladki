"""Accounts and tokens (NFR-02, ADR-0004)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from ostatki.adapters.http.dependencies import (
    ScenarioRepositories,
    get_auth_service,
    get_offer_browsing,
)
from ostatki.adapters.http.protection import Authenticated, by_source
from ostatki.adapters.http.schemas import (
    AccountOut,
    BakeryCardOut,
    CredentialsBody,
    CurrentAccountOut,
    NewAccountBody,
    RefreshBody,
    TokenPairOut,
)
from ostatki.domain.access.errors import TokenInvalid
from ostatki.domain.booking.ids import BakeryId
from ostatki.services.auth_service import AuthService, TokenPair
from ostatki.services.catalog import OfferBrowsing

router = APIRouter(prefix="/v1", tags=["access"])
Auth = Annotated[AuthService, Depends(get_auth_service)]


def _pair(pair: TokenPair) -> TokenPairOut:
    return TokenPairOut(
        access_token=pair.access_token, refresh_token=pair.refresh_token, expires_in=pair.expires_in
    )


@router.post(
    "/accounts",
    status_code=status.HTTP_201_CREATED,
    response_model=AccountOut,
    dependencies=[Depends(by_source("registration"))],
)
async def register_buyer(body: NewAccountBody, response: Response, auth: Auth) -> AccountOut:
    account = await auth.register_buyer(body.email, body.password)
    response.headers["Location"] = "/v1/accounts/current"
    return AccountOut(id=account.id, email=str(account.email), kind=account.kind.value)


@router.get("/accounts/current", response_model=CurrentAccountOut)
async def current_account(
    requester: Authenticated,
    repositories: ScenarioRepositories,
    browsing: Annotated[OfferBrowsing, Depends(get_offer_browsing)],
) -> CurrentAccountOut:
    account = await repositories.accounts.get(requester.account_id)
    if account is None:  # deleted after the token was issued
        raise TokenInvalid("the account is gone")
    bakery = None
    if requester.bakery_id is not None:
        card = (
            await repositories.catalog.bakery(BakeryId(requester.bakery_id))
            if repositories.catalog
            else None
        )
        bakery = BakeryCardOut.of(card) if card else None
    return CurrentAccountOut(
        id=account.id, email=str(account.email), role=requester.role.value, bakery=bakery
    )


@router.post(
    "/auth/tokens",
    response_model=TokenPairOut,
    dependencies=[Depends(by_source("sign_in"))],  # 5 attempts a minute: against guessing
)
async def sign_in(body: CredentialsBody, auth: Auth) -> TokenPairOut:
    return _pair(await auth.sign_in(body.email, body.password))


@router.post("/auth/tokens/refresh", response_model=TokenPairOut)
async def refresh_tokens(body: RefreshBody, auth: Auth) -> TokenPairOut:
    return _pair(await auth.refresh(body.refresh_token))


@router.delete("/auth/tokens/current", status_code=status.HTTP_204_NO_CONTENT)
async def sign_out(requester: Authenticated, auth: Auth) -> Response:
    await auth.sign_out(requester)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
