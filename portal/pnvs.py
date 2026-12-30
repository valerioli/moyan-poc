"""Alibaba Cloud PNVS, server-generated mainland verification codes only.

Required env: MEMBRANE_SMS_PROVIDER=pnvs, MEMBRANE_SMS_ENABLED=1,
MEMBRANE_PHONE_KEY, MEMBRANE_PNVS_ACCESS_KEY_ID, MEMBRANE_PNVS_ACCESS_KEY_SECRET,
MEMBRANE_PNVS_SIGN_NAME, MEMBRANE_PNVS_TEMPLATE_CODE. Use the console's bundled
login/registration template with code and min fields. RAM actions required:
dypns:SendSmsVerifyCode and dypns:CheckSmsVerifyCode. Dedicated credentials.
Optional: set a separate MEMBRANE_PNVS_LOGIN_SCHEME and
MEMBRANE_PNVS_REGISTER_SCHEME if configured in the provider console.
Code attempts, expiry, dashboard switch and shared budget are enforced by identity.
No console output, remote error details, raw phone persistence or automatic retries.

https://help.aliyun.com/zh/pnvs/use-cases/sms-verify-for-individual-developers
https://help.aliyun.com/zh/pnvs/developer-reference/api-dypnsapi-2017-05-25-sendsmsverifycode
https://help.aliyun.com/zh/pnvs/developer-reference/api-dypnsapi-2017-05-25-checksmsverifycode
"""
import os
import re

HOST = "dypnsapi.aliyuncs.com"


class Unavailable(Exception):
    """Return a neutral retry message. Never surface provider data."""


class PermissionDenied(Unavailable):
    """The provider rejected the project account. Never include its error body."""


def _get(name):
    return os.getenv("MEMBRANE_PNVS_" + name, "").strip()


def configured():
    if (os.getenv("MEMBRANE_SMS_ENABLED") != "1" or
            os.getenv("MEMBRANE_SMS_PROVIDER") != "pnvs"):
        return False
    if not all(_get(name) for name in ("ACCESS_KEY_ID", "ACCESS_KEY_SECRET",
                                       "SIGN_NAME", "TEMPLATE_CODE")):
        return False
    login, register = _get("LOGIN_SCHEME"), _get("REGISTER_SCHEME")
    return (not login and not register) or (
        1 <= len(login) <= 20 and 1 <= len(register) <= 20 and login != register)


def _scheme(purpose):
    if purpose not in ("register", "login"):
        raise ValueError("未知验证码用途")
    return _get(purpose.upper() + "_SCHEME")


def context(purpose):
    """Local binding of a pending request to the configured account and scenario."""
    return "pnvs-v1:" + _get("ACCESS_KEY_ID") + ":" + _scheme(purpose)


def _submit(rpc, action, phone, purpose, nonce, **kwargs):
    if not configured() or not re.fullmatch(r"1[3-9][0-9]{9}", phone) or len(nonce) != 16:
        raise Unavailable()
    params = {"CountryCode": "86", "PhoneNumber": phone, "OutId": nonce.hex(), **kwargs}
    scheme = _scheme(purpose)
    if scheme:
        params["SchemeName"] = scheme
    result = rpc(HOST, action, params, _get("ACCESS_KEY_ID"), _get("ACCESS_KEY_SECRET"))
    if isinstance(result, dict) and result.get("Code") == "Forbidden.NoPermission":
        raise PermissionDenied()
    if not (isinstance(result, dict) and result.get("Success") is True and result.get("Code") == "OK"):
        raise Unavailable()
    model = result.get("Model")
    if not isinstance(model, dict) or model.get("OutId") != params["OutId"]:
        raise Unavailable()
    return model


def send(rpc, phone, purpose, nonce):
    model = _submit(rpc, "SendSmsVerifyCode", phone, purpose, nonce,
                    SignName=_get("SIGN_NAME"), TemplateCode=_get("TEMPLATE_CODE"),
                    TemplateParam='{"code":"##code##","min":"5"}', CodeLength=6,
                    CodeType=1, ValidTime=300, Interval=60, DuplicatePolicy=1,
                    ReturnVerifyCode="false", AutoRetry=0)
    return isinstance(model.get("BizId"), str) and bool(model["BizId"].strip())


def verify(rpc, phone, purpose, nonce, digits):
    if not re.fullmatch("[0-9]{6}", digits):
        return False
    model = _submit(rpc, "CheckSmsVerifyCode", phone, purpose, nonce, VerifyCode=digits)
    if model.get("VerifyResult") not in ("PASS", "UNKNOWN"):
        raise Unavailable()
    return model["VerifyResult"] == "PASS"
