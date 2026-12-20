from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
)

Id = Annotated[int, Field(gt=0, le=2147483647)]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    email: EmailStr
    password: SecretStr = Field(min_length=8, max_length=72)

    @field_validator("password")
    @classmethod
    def validate_bytes(cls, v):
        if len(v.get_secret_value().encode()) > 72:
            raise ValueError("Пароль длиннее 72 байт")
        return v


class Registration(Login):
    name: Name


class Profile(Input):
    name: Name
    email: EmailStr


class UserOut(Profile):
    id: int


class Renewal(Input):
    refresh_token: str = Field(max_length=2048)


class Tokens(Renewal):
    access_token: str
    token_type: str = "bearer"


class ProductIn(Input):
    name: Name
    price: int = Field(gt=0, le=1000000000, strict=True)
    stock: int = Field(ge=0, le=10000000, strict=True)


class ProductOut(ProductIn):
    id: int
    seller_id: int
    photo_key: str | None


class ItemIn(Input):
    product_id: Id
    quantity: int = Field(gt=0, le=1000, strict=True)


class ItemOut(ItemIn):
    unit_price: int


class OrderIn(Input):
    address: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)
    ]
    items: list[ItemIn] = Field(min_length=1, max_length=100)

    @field_validator("items")
    @classmethod
    def unique_products(cls, items):
        if len({i.product_id for i in items}) != len(items):
            raise ValueError("Товар указан дважды")
        return items


class OrderOut(BaseModel):
    id: int
    user_id: int
    address: str
    items: list[ItemOut]
    subtotal: int
    delivery: int
    discount: int
    total: int


class Feedback(Input):
    rating: int = Field(ge=1, le=5, strict=True)
    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]


class ReviewIn(Feedback):
    product_id: Id


class ReviewOut(ReviewIn):
    id: int
    user_id: int


class Page(BaseModel):
    limit: int = Field(20, ge=1, le=100)
    offset: int = Field(0, ge=0, le=1000000)


class Quote(BaseModel):
    currency: str
    rub_per_unit: str
    date: str


class Error(BaseModel):
    code: str
    message: str
    request_id: str


class PublicUser(BaseModel):
    id: int
    name: str


class Quantity(Input):
    quantity: int = Field(gt=0, le=1000, strict=True)
