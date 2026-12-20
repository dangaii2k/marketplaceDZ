import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from PIL import Image

os.environ.update(
    DATABASE_URL=os.getenv("TEST_DATABASE_URL", "sqlite+aiosqlite:///:memory:"),
    JWT_SECRET=uuid4().hex,
    S3_KEY="testing",
    S3_SECRET="testing",
    S3_BUCKET="products",
    S3_ENDPOINT=os.getenv("TEST_S3", "http://localhost:5900"),
)
from app.main import app


class MarketTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app).__enter__()
        cls.user, cls.tokens, cls.auth = cls.account()
        _, _, cls.other = cls.account()

    @classmethod
    def tearDownClass(cls):
        cls.client.__exit__(None, None, None)

    @classmethod
    def account(cls):
        data = {"email": uuid4().hex + "@example.org", "password": "Demo-pass-123"}
        r = cls.client.post("/auth/register", json=dict(data, name="Иван"))
        assert r.status_code == 201, r.text
        assert "password_hash" not in r.text
        tokens = cls.client.post("/auth/login", json=data).json()
        return r.json(), tokens, {"Authorization": "Bearer " + tokens["access_token"]}

    def product(self, stock=2, price=500000):
        r = self.client.post(
            "/products",
            headers=self.auth,
            json={"name": "Часы", "price": price, "stock": stock},
        )
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["id"]

    def cart(self, *ids):
        return {
            "address": "Москва",
            "items": [{"product_id": i, "quantity": 1} for i in ids],
        }

    def test_auth(self):
        c = self.client
        self.assertEqual(c.get("/orders").status_code, 401)
        body = {"refresh_token": self.tokens["refresh_token"]}
        self.assertEqual(
            c.get(
                "/orders", headers={"Authorization": "Bearer " + body["refresh_token"]}
            ).status_code,
            401,
        )
        self.assertEqual(c.post("/auth/refresh", json=body).status_code, 200)
        self.assertEqual(c.post("/auth/refresh", json=body).status_code, 401)
        self.assertEqual(c.get("/users/me", headers=self.auth).json(), self.user)

    def test_profile(self):
        u, _, h = self.account()
        path = "/users/" + str(u["id"])
        self.assertEqual(
            self.client.put(
                path, headers=h, json={"name": "Маша", "email": u["email"]}
            ).status_code,
            200,
        )
        self.assertEqual(self.client.delete(path, headers=h).status_code, 204)
        self.assertEqual(self.client.get("/orders", headers=h).status_code, 401)

    def test_checkout(self):
        c = self.client
        a, b = self.product(), self.product(0)
        cart = self.cart(a, b)
        self.assertEqual(
            c.post("/orders", headers=self.auth, json=cart).status_code, 409
        )
        path = f"/products/{a}"
        self.assertEqual(c.get(path).json()["stock"], 2)
        self.assertEqual(
            c.post("/orders", headers=self.auth, json=self.cart(a, a)).status_code, 422
        )
        cart = self.cart(a)
        cart["items"][0]["quantity"] = 2
        r = c.post("/orders", headers=self.auth, json=cart)
        self.assertEqual(r.status_code, 201, r.text)
        order = r.json()
        self.assertEqual(
            (order["total"], order["discount"], order["delivery"]), (900000, 100000, 0)
        )
        url = f"/orders/{order['id']}"
        self.assertEqual(c.get(url, headers=self.other).status_code, 403)
        self.assertEqual(c.delete(path, headers=self.auth).status_code, 409)
        r = c.put(url, headers=self.auth, json=self.cart(a))
        self.assertEqual(r.json()["total"], 500000, r.text)
        self.assertEqual(c.get(path).json()["stock"], 1)
        self.assertEqual(c.delete(url, headers=self.auth).status_code, 204)
        self.assertEqual(c.get(path).json()["stock"], 2)

    def test_review(self):
        p = self.product()
        data = {"product_id": p, "text": "Хорошо", "rating": 4}
        r = self.client.post("/reviews", headers=self.auth, json=data)
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(
            self.client.post("/reviews", headers=self.auth, json=data).status_code, 409
        )
        url = "/reviews/" + str(r.json()["id"])
        self.assertEqual(self.client.delete(url, headers=self.other).status_code, 403)
        self.assertEqual(self.client.delete(url, headers=self.auth).status_code, 204)

    def test_docs_and_validation(self):
        c = self.client
        self.assertEqual(c.get("/docs").status_code, 200)
        self.assertIn("/orders", c.get("/openapi.json").json()["paths"])
        r = c.get("/products?limit=0")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["request_id"], r.headers["x-request-id"])
        self.assertEqual(c.get("/products?limit=1&q=Часы").status_code, 200)

    def test_rate(self):
        xml = b'<ValCurs Date="01.01.2025"><Valute><CharCode>JPY</CharCode><Nominal>100</Nominal><Value>60,50</Value></Valute></ValCurs>'
        response = httpx.Response(
            200, content=xml, request=httpx.Request("GET", "https://example.org")
        )
        with patch("httpx.AsyncClient.get", new=AsyncMock(return_value=response)):
            self.assertEqual(
                self.client.get("/rates/JPY").json()["rub_per_unit"], "0.605"
            )

    def test_invalid_photo(self):
        url = f"/products/{self.product()}/photo"
        self.assertEqual(
            self.client.post(
                url, headers=self.auth, files={"file": ("a.jpg", b"bad")}
            ).status_code,
            415,
        )

    @unittest.skipUnless(os.getenv("TEST_S3"), "Requires S3 test bucket")
    def test_photo(self):
        url = f"/products/{self.product()}/photo"
        buf = BytesIO()
        Image.new("RGB", (4, 3)).save(buf, "PNG")
        r = self.client.post(
            url, headers=self.auth, files={"file": ("a.png", buf.getvalue())}
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(Image.open(BytesIO(self.client.get(url).content)).size, (4, 3))

    @unittest.skipUnless(
        os.environ["DATABASE_URL"].startswith("postgresql"), "Requires PostgreSQL"
    )
    def test_race(self):
        body = self.cart(self.product(1, 100))
        with ThreadPoolExecutor(2) as pool:
            results = list(
                pool.map(
                    lambda h: self.client.post("/orders", headers=h, json=body),
                    [self.auth, self.other],
                )
            )
        self.assertEqual(sorted(r.status_code for r in results), [201, 409])
        self.assertEqual(
            next(r.json()["total"] for r in results if r.status_code == 201), 30000
        )

    def test_items(self):
        a, b = self.product(), self.product()
        c = self.client
        order = c.post("/orders", headers=self.auth, json=self.cart(a)).json()
        url = f"/orders/{order['id']}/items"
        r = c.post(url, headers=self.auth, json={"product_id": b, "quantity": 1})
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual(
            c.put(f"{url}/{b}", headers=self.auth, json={"quantity": 2}).json()[
                "total"
            ],
            1350000,
        )
        self.assertEqual(c.get(f"{url}/{b}", headers=self.auth).json()["quantity"], 2)
        self.assertEqual(
            c.delete(f"{url}/{b}", headers=self.auth).json()["total"], 500000
        )
        self.assertEqual(c.delete(f"{url}/{a}", headers=self.auth).status_code, 409)
        self.assertEqual(c.get(f"/products/{b}").json()["stock"], 2)
