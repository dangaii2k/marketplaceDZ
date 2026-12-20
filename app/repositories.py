from sqlalchemy import delete, event, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from .config import settings
from .models import Base, Order, Product, Refresh, Review, User

engine = create_async_engine(settings.database_url, pool_pre_ping=True)
sessions = async_sessionmaker(engine, expire_on_commit=False)

if engine.dialect.name == "sqlite":

    @event.listens_for(engine.sync_engine, "connect")
    def enable_fk(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")


async def initialize():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def transaction():
    async with sessions.begin() as session:
        yield session


class Repository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def save(self, obj):
        self.db.add(obj)
        await self.db.flush()
        return obj

    async def remove(self, obj):
        await self.db.delete(obj)
        await self.db.flush()

    async def get(self, model, key, lock=False):
        stmt = select(model).where(model.id == key)
        if lock:
            stmt = stmt.with_for_update().execution_options(populate_existing=True)
        return await self.db.scalar(stmt)

    async def by_email(self, email):
        return await self.db.scalar(select(User).where(User.email == email))

    async def consume(self, jti, user_id):
        stmt = (
            delete(Refresh)
            .where(Refresh.jti == jti, Refresh.user_id == user_id)
            .returning(Refresh.jti)
        )
        return await self.db.scalar(stmt)

    async def clean_tokens(self, now):
        await self.db.execute(delete(Refresh).where(Refresh.expires <= now))

    async def page(self, model, page, *filters):
        stmt = (
            select(model)
            .where(*filters)
            .order_by(model.id)
            .limit(page.limit)
            .offset(page.offset)
        )
        return (await self.db.scalars(stmt)).all()

    async def users(self, page, q):
        return await self.page(User, page, User.name.icontains(q, autoescape=True))

    async def products(self, page, q, available):
        return await self.page(
            Product,
            page,
            Product.name.icontains(q, autoescape=True),
            Product.stock > 0 if available else True,
        )

    async def orders(self, page, uid, minimum):
        return await self.page(
            Order, page, Order.user_id == uid, Order.total >= minimum
        )

    async def reviews(self, page, pid):
        return await self.page(Review, page, Review.product_id == pid if pid else True)

    async def lock_products(self, ids):
        stmt = (
            select(Product)
            .where(Product.id.in_(ids))
            .order_by(Product.id)
            .with_for_update()
        )
        return {p.id: p for p in (await self.db.scalars(stmt)).all()}
