import asyncio
import json
import logging

import aiohttp

import config

BASE_URL = "https://app.platega.io"


class PlategaError(Exception):
    pass


class PlategaTemporary(PlategaError):
    pass


class PlategaLimit(PlategaError):
    pass


LIMIT_TEXT = ("Сумма заказа слишком большая для оплаты СБП (максимум около {m} ₽ за один платёж). "
              "Разбей заказ на несколько частей или оплати звёздами.")


# после 401/403 запросы не шлются до перезапуска, чтобы снова не получить бан
_blocked = ""


def cfg(name, default=""):
    return getattr(config, name, default)


def method_list():
    return cfg("PLATEGA_METHODS", [(2, "🏦 СБП (авто)")])


def enabled():
    return bool(not _blocked and cfg("PLATEGA_ENABLED", "1") == "1" and cfg("PLATEGA_MERCHANT_ID") and cfg("PLATEGA_SECRET"))


def methods():
    return [(f"pg{mid}", label) for mid, label in method_list()] if enabled() else []


def _headers():
    return {
        "X-MerchantId": cfg("PLATEGA_MERCHANT_ID"),
        "X-Secret": cfg("PLATEGA_SECRET"),
        "Content-Type": "application/json",
    }


async def _request(method, path, body=None):
    # 502/503 и обрыв соединения у Platega обычно временные: пробуем до 3 раз
    for attempt in range(3):
        try:
            return await _request_once(method, path, body)
        except (PlategaTemporary, aiohttp.ClientConnectorError):
            if attempt == 2:
                raise
            await asyncio.sleep(2)


async def _request_once(method, path, body=None):
    global _blocked
    if _blocked:
        raise PlategaError(f"Platega остановлена до перезапуска: {_blocked}")
    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as session:
        async with session.request(method, BASE_URL + path, json=body, headers=_headers(), allow_redirects=False) as resp:
            text = await resp.text()
            if resp.status in (401, 403):
                _blocked = f"HTTP {resp.status}: {text[:300]}"
                raise PlategaError(_blocked)
            if resp.status != 200:
                if "limit" in text.lower():
                    raise PlategaLimit(LIMIT_TEXT.format(m=cfg("PLATEGA_MAX_AMOUNT", 20000)))
                err = PlategaTemporary if resp.status in (502, 503) else PlategaError
                raise err(f"HTTP {resp.status}: {text[:300]}")
            try:
                return json.loads(text)
            except ValueError:
                raise PlategaError(f"не JSON в ответе: {text[:300]}")


async def create_payment(amount, method_id, description, payload, return_url):
    mx = cfg("PLATEGA_MAX_AMOUNT", 0)
    if mx and amount > mx:
        raise PlategaLimit(LIMIT_TEXT.format(m=mx))
    body = {
        "paymentMethod": method_id,
        "paymentDetails": {"amount": amount, "currency": "RUB"},
        "description": description,
        "return": return_url,
        "failedUrl": return_url,
        "payload": payload,
    }
    data = await _request("POST", "/transaction/process", body)
    tx_id = data.get("transactionId") or data.get("id")
    url = data.get("redirect") or data.get("url")
    if not tx_id or not url:
        raise PlategaError(f"неожиданный ответ: {str(data)[:300]}")
    return tx_id, url


async def get_transaction(tx_id):
    # Authenticated transaction detail endpoint; caller validates identity/amount/currency.
    # No redirects to an untrusted target carrying the merchant's headers.
    return await _request("GET", f"/transaction/{tx_id}")


async def get_status(tx_id):
    data = await get_transaction(tx_id)
    status = data.get("status")
    if status is None:
        logging.warning("platega: в ответе нет status: %s", str(data)[:300])
        return None
    return str(status).upper()
