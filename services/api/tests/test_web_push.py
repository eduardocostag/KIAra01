import hashlib
import hmac
import json
import struct

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from kiara_api import web_push as wp


def _h(key, data):
    return hmac.new(key, data, hashlib.sha256).digest()


def _decrypt(body: bytes, ua_private, auth: bytes) -> bytes:
    """The phone's side of RFC 8291, written independently from the sender."""
    salt, rs, idlen = body[:16], struct.unpack("!I", body[16:20])[0], body[20]
    as_public = body[21:21 + idlen]
    assert rs == 4096 and idlen == 65
    ua_public = wp._point(ua_private.public_key())
    shared = ua_private.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_public))
    ikm = _h(_h(auth, shared), b"WebPush: info\x00" + ua_public + as_public + b"\x01")
    prk = _h(salt, ikm)
    plain = AESGCM(_h(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]).decrypt(_h(prk, b"Content-Encoding: nonce\x00\x01")[:12], body[21 + idlen:], None)
    assert plain.endswith(b"\x02")
    return plain[:-1]


def test_message_round_trips_through_rfc8291():
    phone = ec.generate_private_key(ec.SECP256R1())
    auth = b"0123456789abcdef"
    message = json.dumps({"title": "Post pronto para postar", "body": "Padaria Sol: Panetone"}).encode()
    body = wp.encrypt(message, wp.b64(wp._point(phone.public_key())), wp.b64(auth))
    assert _decrypt(body, phone, auth) == message


def test_vapid_header_is_signed_for_the_push_service_origin():
    raw = wp.b64(ec.generate_private_key(ec.SECP256R1()).private_numbers().private_value.to_bytes(32, "big"))
    key = wp.vapid_key(raw)
    header = wp.vapid_header("https://fcm.googleapis.com/fcm/send/abc", key)
    token = header.split("t=")[1].split(",")[0]
    claims = jwt.decode(token, key.public_key(), algorithms=["ES256"], audience="https://fcm.googleapis.com")
    assert claims["sub"].startswith("https://") and header.endswith(wp.public_key_b64(key))
    assert len(wp.unb64(wp.public_key_b64(key))) == 65
    assert wp.vapid_key("") is None and wp.vapid_key("not-a-key!") is None


def test_only_real_push_services_are_called():
    assert wp.allowed_endpoint("https://fcm.googleapis.com/fcm/send/abc")
    assert wp.allowed_endpoint("https://web.push.apple.com/QF7x")
    assert wp.allowed_endpoint("https://updates.push.services.mozilla.com/wpush/v2/x")
    assert wp.allowed_endpoint("https://wns2-bl2p.notify.windows.com/w/?token=x")
    assert not wp.allowed_endpoint("http://fcm.googleapis.com/x")
    assert not wp.allowed_endpoint("https://fcm.googleapis.com.evil.example/x")
    assert not wp.allowed_endpoint("https://169.254.169.254/latest")
    assert not wp.allowed_endpoint("https://fcm.googleapis.com:8443/x")
