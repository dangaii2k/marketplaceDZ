from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response, UploadFile

from . import dependencies as deps
from . import schemas as s
from .adapters import CentralBank
from .models import User
from .services import Accounts, Catalog, Orders, Reviews

router = APIRouter(
    responses={code: {"model": s.Error} for code in (401, 403, 404, 409, 422, 502)}
)
Current = Annotated[User, Depends(deps.current)]
Auth = Annotated[Accounts, Depends(deps.accounts)]
Products = Annotated[Catalog, Depends(deps.catalog)]
Purchases = Annotated[Orders, Depends(deps.orders)]
Feedback = Annotated[Reviews, Depends(deps.reviews)]
Pagination = Annotated[s.Page, Depends()]
Search = Annotated[str, Query(max_length=100)]


@router.post("/auth/register", response_model=s.UserOut, status_code=201, tags=["Auth"])
@router.post("/users", response_model=s.UserOut, status_code=201, tags=["Users"])
async def register(data: s.Registration, service: Auth):
    return await service.register(data)


@router.post("/auth/login", response_model=s.Tokens, tags=["Auth"])
async def login(data: s.Login, service: Auth):
    return await service.login(data)


@router.post("/auth/refresh", response_model=s.Tokens, tags=["Auth"])
async def refresh(data: s.Renewal, service: Auth):
    return await service.renew(data)


@router.get("/users/me", response_model=s.UserOut, tags=["Users"])
async def profile(user: Current):
    return user


@router.post("/products/{key}/photo", response_model=s.ProductOut, tags=["Products"])
async def upload_photo(key: s.Id, file: UploadFile, user: Current, service: Products):
    return await service.upload(key, file, user)


@router.get(
    "/products/{key}/photo",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
    tags=["Products"],
)
async def get_photo(key: s.Id, service: Products):
    return Response(await service.photo(key), media_type="image/jpeg")


@router.get("/rates/{currency}", response_model=s.Quote, tags=["Rates"])
async def exchange_rate(
    currency: Annotated[str, Path(pattern="^[A-Z]{3}$")],
    service: Annotated[CentralBank, Depends()],
):
    return await service.rate(currency)


@router.get(
    "/users", tags=["Users"], status_code=200, response_model=list[s.PublicUser]
)
async def list_user(service: Auth, page: Pagination, user: Current, q: Search = ""):
    return await service.list(page, q)


@router.get(
    "/users/{key}", tags=["Users"], status_code=200, response_model=s.PublicUser
)
async def get_user(service: Auth, key: s.Id, user: Current):
    return await service.get(key)


@router.put(
    "/users/{key}", tags=["Users"], status_code=200, response_model=s.PublicUser
)
async def update_user(service: Auth, key: s.Id, data: s.Profile, user: Current):
    return await service.update(key, data, user)


@router.delete("/users/{key}", tags=["Users"], status_code=204)
async def delete_user(service: Auth, key: s.Id, user: Current):
    return await service.remove(key, user)


@router.get(
    "/products", tags=["Products"], status_code=200, response_model=list[s.ProductOut]
)
async def list_product(
    service: Products, page: Pagination, q: Search = "", available: bool = False
):
    return await service.list(page, q, available)


@router.get(
    "/products/{key}", tags=["Products"], status_code=200, response_model=s.ProductOut
)
async def get_product(service: Products, key: s.Id):
    return await service.get(key)


@router.post(
    "/products", tags=["Products"], status_code=201, response_model=s.ProductOut
)
async def create_product(service: Products, data: s.ProductIn, user: Current):
    return await service.create(data, user)


@router.put(
    "/products/{key}", tags=["Products"], status_code=200, response_model=s.ProductOut
)
async def update_product(
    service: Products, key: s.Id, data: s.ProductIn, user: Current
):
    return await service.update(key, data, user)


@router.delete("/products/{key}", tags=["Products"], status_code=204)
async def delete_product(service: Products, key: s.Id, user: Current):
    return await service.remove(key, user)


@router.get(
    "/orders", tags=["Orders"], status_code=200, response_model=list[s.OrderOut]
)
async def list_order(
    service: Purchases,
    page: Pagination,
    user: Current,
    minimum: Annotated[int, Query(ge=0, le=10**15)] = 0,
):
    return await service.list(page, user, minimum)


@router.get(
    "/orders/{key}", tags=["Orders"], status_code=200, response_model=s.OrderOut
)
async def get_order(service: Purchases, key: s.Id, user: Current):
    return await service.get(key, user)


@router.post("/orders", tags=["Orders"], status_code=201, response_model=s.OrderOut)
async def create_order(service: Purchases, data: s.OrderIn, user: Current):
    return await service.change(None, data, user)


@router.put(
    "/orders/{key}", tags=["Orders"], status_code=200, response_model=s.OrderOut
)
async def update_order(service: Purchases, key: s.Id, data: s.OrderIn, user: Current):
    return await service.change(key, data, user)


@router.delete("/orders/{key}", tags=["Orders"], status_code=204)
async def delete_order(service: Purchases, key: s.Id, user: Current):
    return await service.change(key, None, user)


@router.get(
    "/reviews", tags=["Reviews"], status_code=200, response_model=list[s.ReviewOut]
)
async def list_review(
    service: Feedback, page: Pagination, product_id: s.Id | None = None
):
    return await service.list(page, product_id)


@router.get(
    "/reviews/{key}", tags=["Reviews"], status_code=200, response_model=s.ReviewOut
)
async def get_review(service: Feedback, key: s.Id):
    return await service.get(key)


@router.post("/reviews", tags=["Reviews"], status_code=201, response_model=s.ReviewOut)
async def create_review(service: Feedback, data: s.ReviewIn, user: Current):
    return await service.create(data, user)


@router.put(
    "/reviews/{key}", tags=["Reviews"], status_code=200, response_model=s.ReviewOut
)
async def update_review(service: Feedback, key: s.Id, data: s.Feedback, user: Current):
    return await service.update(key, data, user)


@router.delete("/reviews/{key}", tags=["Reviews"], status_code=204)
async def delete_review(service: Feedback, key: s.Id, user: Current):
    return await service.remove(key, user)


@router.get("/orders/{key}/items", response_model=list[s.ItemOut], tags=["Order items"])
async def list_items(
    key: s.Id,
    user: Current,
    service: Purchases,
    page: Pagination,
    product_id: s.Id | None = None,
):
    return await service.items(key, user, page, product_id)


@router.get("/orders/{key}/items/{pid}", response_model=s.ItemOut, tags=["Order items"])
async def get_item(key: s.Id, pid: s.Id, user: Current, service: Purchases):
    return await service.item(key, user, pid)


@router.post(
    "/orders/{key}/items",
    response_model=s.OrderOut,
    status_code=201,
    tags=["Order items"],
)
async def add_item(key: s.Id, data: s.ItemIn, user: Current, service: Purchases):
    return await service.edit_item(
        key, user, data.product_id, data.quantity, create=True
    )


@router.put(
    "/orders/{key}/items/{pid}", response_model=s.OrderOut, tags=["Order items"]
)
async def update_item(
    key: s.Id, pid: s.Id, data: s.Quantity, user: Current, service: Purchases
):
    return await service.edit_item(key, user, pid, data.quantity)


@router.delete(
    "/orders/{key}/items/{pid}", response_model=s.OrderOut, tags=["Order items"]
)
async def remove_item(key: s.Id, pid: s.Id, user: Current, service: Purchases):
    return await service.edit_item(key, user, pid, None)
