from decimal import Decimal, InvalidOperation
from io import BytesIO
from uuid import uuid4
from xml.etree.ElementTree import ParseError

import aioboto3
import httpx
from botocore.exceptions import BotoCoreError, ClientError
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from PIL import Image, UnidentifiedImageError

from .config import settings
from .errors import DomainError, NotFound


class CentralBank:
    async def rate(self, currency):
        try:
            async with httpx.AsyncClient(timeout=6) as client:
                response = await client.get(settings.rates_url)
                response.raise_for_status()
            root = ElementTree.fromstring(response.content)
            if root.tag != "ValCurs":
                raise ValueError
            for node in root.findall("Valute"):
                if node.findtext("CharCode") == currency:
                    rate = Decimal(node.findtext("Value", "").replace(",", ".")) / int(
                        node.findtext("Nominal", "")
                    )
                    if not rate.is_finite() or rate <= 0:
                        raise ValueError
                    return {
                        "currency": currency,
                        "rub_per_unit": format(rate, "f"),
                        "date": root.attrib["Date"],
                    }
        except (
            httpx.HTTPError,
            ParseError,
            DefusedXmlException,
            InvalidOperation,
            ValueError,
            KeyError,
            ZeroDivisionError,
        ) as exc:
            raise DomainError(502, "rates_error", "Нет ответа с курсами ЦБ") from exc
        raise NotFound("Валюта")


def normalize(data):
    try:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG"]) as img:
            if img.width * img.height > 12000000:
                raise ValueError
            result = BytesIO()
            img.convert("RGB").save(result, "JPEG", quality=88)
            return result.getvalue()
    except (
        UnidentifiedImageError,
        ValueError,
        OSError,
        Image.DecompressionBombError,
    ) as exc:
        raise DomainError(
            415, "invalid_image", "Ожидается JPEG или PNG до 12 Мп"
        ) from exc


class S3:
    async def request(self, method, **kwargs):
        try:
            async with aioboto3.Session().client(
                "s3",
                endpoint_url=settings.s3_endpoint,
                region_name=settings.s3_region,
                aws_access_key_id=settings.s3_key,
                aws_secret_access_key=settings.s3_secret,
            ) as client:
                response = await getattr(client, method)(
                    Bucket=settings.s3_bucket, **kwargs
                )
                if method == "get_object":
                    return await response["Body"].read()
        except (TimeoutError, BotoCoreError, ClientError) as exc:
            raise DomainError(
                502, "storage_error", "Ошибка хранилища фотографий"
            ) from exc

    async def upload(self, data):
        key = f"products/{uuid4().hex}.jpg"
        await self.request("put_object", Key=key, Body=data, ContentType="image/jpeg")
        return key

    async def download(self, key):
        return await self.request("get_object", Key=key)
