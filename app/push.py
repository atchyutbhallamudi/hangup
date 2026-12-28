"""Alerts on a guardian's phone, sent through the phone's own browser (Web Push)."""

import asyncio
import hmac
import json
import re

import requests
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from py_vapid import Vapid02, b64urlencode
from pywebpush import WebPushException, webpush

# Guardians send us the address to alert, so only accept the real push services. Otherwise someone
# could make this server send requests to any address they like.
SERVICES = (
    "fcm.googleapis.com",
    "push.services.mozilla.com",
    "push.apple.com",
    "notify.windows.com",
)
# Two programs can read a strange address differently, for example one with a backslash or an @.
# This pattern leaves no room for that: a plain host name, and then a slash.
ADDRESS = re.compile(rf"https://([a-z0-9-]+\.)*({'|'.join(map(re.escape, SERVICES))})/[!-~]*")
CONTACT = "https://hangup.onrender.com"  # push services ask who is sending
SECONDS_TO_LIVE = 120  # an alert about a call is useless later
P256_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


def is_push_service(address: str) -> bool:
    return ADDRESS.fullmatch(address) is not None


class Push:
    def __init__(self, secret: str):
        # The key pair comes from the server's secret, so there is no extra setting to look after.
        digest = hmac.new(secret.encode(), b"push alerts", "sha512").digest()
        number = int.from_bytes(digest, "big") % (P256_ORDER - 1) + 1
        self._key = Vapid02(ec.derive_private_key(number, ec.SECP256R1()))
        point = self._key.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        self.public_key = b64urlencode(point)

    async def send(self, subscription: str, message: dict, seconds: int = SECONDS_TO_LIVE) -> bool:
        """Return False if this phone no longer accepts alerts."""

        def work() -> bool:
            session = requests.Session()
            session.max_redirects = 0  # a redirect could lead anywhere, so it is an error
            try:
                webpush(
                    json.loads(subscription),
                    json.dumps(message),
                    vapid_private_key=self._key,
                    vapid_claims={"sub": CONTACT},
                    ttl=seconds,
                    headers={"Urgency": "high"},
                    timeout=10,
                    requests_session=session,
                )
            except WebPushException as error:
                if error.response is not None and error.response.status_code in (404, 410):
                    return False
                raise
            return True

        return await asyncio.to_thread(work)
