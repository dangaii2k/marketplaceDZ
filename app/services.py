import asyncio
import time
from uuid import uuid4

import bcrypt
import jwt

from .adapters import S3, normalize
from .config import settings
from .errors import DomainError, InsufficientStock, NotFound, Unauthorized
from .models import Order, OrderItem, Product, Refresh, Review, User
from .repositories import Repository
from .schemas import ItemIn, OrderIn


def owner(actual, uid):
    if actual != uid:
        raise DomainError(403, "forbidden", "Недостаточно прав")


class Service:
    def __init__(self, repo: Repository):
        self.repo = repo

    async def require(self, model, key, title, lock=False):
        obj = await self.repo.get(model, key, lock)
        if obj is None:
            raise NotFound(title)
        return obj


class Accounts(Service):
    async def register(self, data):
        email = data.email.lower()
        if await self.repo.by_email(email):
            raise DomainError(409, "email_taken", "Адрес уже занят")
        hashed = await asyncio.to_thread(
            bcrypt.hashpw, data.password.get_secret_value().encode(), bcrypt.gensalt()
        )
        return await self.repo.save(
            User(email=email, name=data.name, password_hash=hashed.decode())
        )

    async def login(self, data):
        user = await self.repo.by_email(data.email.lower())
        if not user or not await asyncio.to_thread(
            bcrypt.checkpw,
            data.password.get_secret_value().encode(),
            user.password_hash.encode(),
        ):
            raise Unauthorized()
        return await self.issue(user)

    async def issue(self, user):
        now = int(time.time())
        expiry = now + settings.refresh_days * 86400
        jti = uuid4().hex
        await self.repo.clean_tokens(now)
        await self.repo.save(Refresh(jti=jti, user_id=user.id, expires=expiry))

        def encode(kind, end):
            return jwt.encode(
                {
                    "sub": str(user.id),
                    "iat": now,
                    "exp": end,
                    "kind": kind,
                    "jti": jti,
                    "version": user.version,
                },
                settings.jwt_secret,
                algorithm="HS256",
            )

        return {
            "access_token": encode("access", now + settings.access_minutes * 60),
            "refresh_token": encode("refresh", expiry),
        }

    async def authenticate(self, token, kind="access"):
        try:
            claims = jwt.decode(
                token,
                settings.jwt_secret,
                algorithms=["HS256"],
                options={"require": ["exp", "sub", "kind", "jti", "version"]},
            )
            if claims["kind"] != kind:
                raise Unauthorized()
            user = await self.repo.get(User, int(claims["sub"]))
            if not user or user.version != claims["version"]:
                raise Unauthorized()
            if kind == "refresh" and not await self.repo.consume(
                claims["jti"], user.id
            ):
                raise Unauthorized()
            return user
        except (jwt.InvalidTokenError, ValueError) as exc:
            raise Unauthorized() from exc

    async def renew(self, data):
        return await self.issue(await self.authenticate(data.refresh_token, "refresh"))

    async def get(self, key):
        return await self.require(User, key, "Пользователь")

    async def update(self, key, data, user):
        owner(key, user.id)
        user.email = data.email.lower()
        user.name = data.name
        return await self.repo.save(user)

    async def remove(self, key, user):
        owner(key, user.id)
        await self.repo.remove(user)

    async def list(self, page, q):
        return await self.repo.users(page, q)


class Catalog(Service):
    def __init__(self, repo: Repository, storage: S3):
        super().__init__(repo)
        self.storage = storage

    async def list(self, page, q, available):
        return await self.repo.products(page, q, available)

    async def get(self, key):
        return await self.require(Product, key, "Товар")

    async def create(self, data, user):
        return await self.repo.save(Product(seller_id=user.id, **data.model_dump()))

    async def editable(self, key, user):
        product = await self.require(Product, key, "Товар", True)
        owner(product.seller_id, user.id)
        return product

    async def update(self, key, data, user):
        product = await self.editable(key, user)
        product.name, product.price, product.stock = data.name, data.price, data.stock
        return await self.repo.save(product)

    async def remove(self, key, user):
        await self.repo.remove(await self.editable(key, user))

    async def upload(self, key, file, user):
        product = await self.get(key)
        owner(product.seller_id, user.id)
        limit = 5 * 1024 * 1024
        data = await file.read(limit + 1)
        if len(data) > limit:
            raise DomainError(413, "too_large", "Лимит 5 МиБ")
        product.photo_key = await self.storage.upload(
            await asyncio.to_thread(normalize, data)
        )
        return await self.repo.save(product)

    async def photo(self, key):
        product = await self.get(key)
        if not product.photo_key:
            raise NotFound("Фотография")
        return await self.storage.download(product.photo_key)


class Reviews(Service):
    async def list(self, page, pid):
        return await self.repo.reviews(page, pid)

    async def get(self, key):
        return await self.require(Review, key, "Отзыв")

    async def create(self, data, user):
        await self.require(Product, data.product_id, "Товар")
        return await self.repo.save(Review(user_id=user.id, **data.model_dump()))

    async def update(self, key, data, user):
        review = await self.get(key)
        owner(review.user_id, user.id)
        review.rating, review.text = data.rating, data.text
        return await self.repo.save(review)

    async def remove(self, key, user):
        review = await self.get(key)
        owner(review.user_id, user.id)
        await self.repo.remove(review)


def calculate(order):
    order.subtotal = sum(i.quantity * i.unit_price for i in order.items)
    order.discount = (
        (order.subtotal * 10 + 50) // 100 if order.subtotal >= 1000000 else 0
    )
    net = order.subtotal - order.discount
    order.delivery = 0 if net >= 500000 else 29900
    order.total = net + order.delivery


class Orders(Service):
    async def list(self, page, user, minimum):
        return await self.repo.orders(page, user.id, minimum)

    async def get(self, key, user, lock=False):
        order = await self.require(Order, key, "Заказ", lock)
        owner(order.user_id, user.id)
        return order

    async def change(self, key, data, user):
        order = (
            await self.get(key, user, True) if key else Order(user_id=user.id, items=[])
        )
        return await self.apply_changes(order, data)

    async def apply_changes(self, order, data):
        old = {i.product_id: i for i in order.items}
        wanted = {i.product_id: i.quantity for i in data.items} if data else {}
        # Lock in ascending order even if two carts list products in reverse.
        products = await self.repo.lock_products(old.keys() | wanted.keys())
        for pid in sorted(old.keys() | wanted.keys()):
            if pid not in products:
                raise NotFound(f"Товар {pid}")
            product = products[pid]
            available = product.stock + (old[pid].quantity if pid in old else 0)
            qty = wanted.get(pid, 0)
            if qty > available:
                raise InsufficientStock(pid, available)
            product.stock = available - qty
            if pid in old:
                if qty:
                    old[pid].quantity = qty
                else:
                    order.items.remove(old[pid])
            elif qty:
                order.items.append(
                    OrderItem(product_id=pid, quantity=qty, unit_price=product.price)
                )
        if data is None:
            return await self.repo.remove(order)
        order.address = data.address
        calculate(order)
        return await self.repo.save(order)

    async def items(self, key, user, page, product_id):
        order = await self.get(key, user)
        rows = [i for i in order.items if not product_id or i.product_id == product_id]
        return rows[page.offset : page.offset + page.limit]

    async def item(self, key, user, pid):
        order = await self.get(key, user)
        for row in order.items:
            if row.product_id == pid:
                return row
        raise NotFound("Позиция")

    async def edit_item(self, key, user, pid, quantity, create=False):
        order = await self.get(key, user, True)
        rows = {i.product_id: i.quantity for i in order.items}
        if create:
            if pid in rows or len(rows) >= 100:
                raise DomainError(
                    409, "item_conflict", "Повтор товара или достигнут лимит позиций"
                )
        elif pid not in rows:
            raise NotFound("Позиция")
        if quantity is None:
            del rows[pid]
            if not rows:
                raise DomainError(409, "empty_order", "Для отмены удалите весь заказ")
        else:
            rows[pid] = quantity
        data = OrderIn(
            address=order.address,
            items=[ItemIn(product_id=p, quantity=q) for p, q in rows.items()],
        )
        return await self.apply_changes(order, data)
