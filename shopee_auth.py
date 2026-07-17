import hashlib
import hmac
import os
import time

import httpx
from dotenv import load_dotenv
from fastapi import APIRouter
from fastapi.responses import RedirectResponse

load_dotenv()

SHOPEE_HOST = "https://openplatform.sandbox.test-stable.shopee.sg"

PARTNER_ID = os.environ["SHOPEE_PARTNER_ID"]
PARTNER_KEY = os.environ["SHOPEE_PARTNER_KEY"]
REDIRECT_URL = os.environ["SHOPEE_REDIRECT_URL"]

router = APIRouter(prefix="/auth/shopee", tags=["shopee-auth"])


def _sign(path: str, timestamp: int) -> str:
    base_string = f"{PARTNER_ID}{path}{timestamp}".encode()
    return hmac.new(PARTNER_KEY.encode(), base_string, hashlib.sha256).hexdigest()


@router.get("/login")
def shopee_login():
    """Redireciona para a tela de autorização OAuth da Shopee (sandbox)."""
    timestamp = int(time.time())
    path = "/api/v2/shop/auth_partner"
    sign = _sign(path, timestamp)

    url = (
        f"{SHOPEE_HOST}{path}"
        f"?partner_id={PARTNER_ID}&timestamp={timestamp}&sign={sign}"
        f"&redirect={REDIRECT_URL}"
    )
    return RedirectResponse(url)


@router.get("/callback")
async def shopee_callback(code: str, shop_id: int):
    """Recebe o redirect da Shopee e troca o `code` pelo access_token/refresh_token."""
    timestamp = int(time.time())
    path = "/api/v2/auth/token/get"
    sign = _sign(path, timestamp)

    params = {"partner_id": PARTNER_ID, "timestamp": timestamp, "sign": sign}
    body = {"code": code, "shop_id": shop_id, "partner_id": int(PARTNER_ID)}

    async with httpx.AsyncClient() as client:
        response = await client.post(f"{SHOPEE_HOST}{path}", params=params, json=body)

    return response.json()
