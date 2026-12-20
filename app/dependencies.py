from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from .adapters import S3
from .errors import Unauthorized
from .repositories import Repository, transaction
from .services import Accounts, Catalog, Orders, Reviews


async def repository(
    db: Annotated[AsyncSession, Depends(transaction, scope="function")],
):
    return Repository(db)


Repo = Annotated[Repository, Depends(repository)]


async def accounts(repo: Repo):
    return Accounts(repo)


async def catalog(repo: Repo, storage: Annotated[S3, Depends()]):
    return Catalog(repo, storage)


async def reviews(repo: Repo):
    return Reviews(repo)


async def orders(repo: Repo):
    return Orders(repo)


async def current(
    service: Annotated[Accounts, Depends(accounts)],
    auth: Annotated[
        HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))
    ],
):
    if not auth:
        raise Unauthorized()
    return await service.authenticate(auth.credentials)
