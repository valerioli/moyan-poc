"""In-memory PNVS tests. Both credential sources and HTTPS are replaced before use."""
import json
import os
import sqlite3
import unittest
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

import identity
import pnvs


class PNVS(unittest.TestCase):
    phone = "13900000000"
    digits = "003189"
    password = "test-only-local-password"

    def setUp(self):
        self.config = dict(MEMBRANE_SMS_PROVIDER="pnvs", MEMBRANE_SMS_ENABLED="1",
                           MEMBRANE_PHONE_KEY="only-tests" * 5,
                           MEMBRANE_PNVS_ACCESS_KEY_ID="isolated-pnvs-key",
                           MEMBRANE_PNVS_ACCESS_KEY_SECRET="only-for-a-unit-test",
                           MEMBRANE_PNVS_SIGN_NAME="隔离验码测试",
                           MEMBRANE_PNVS_TEMPLATE_CODE="100001",
                           MEMBRANE_SMS_DAILY_LIMIT="4")
        self.enterContext(patch.object(os, "environ", self.config))
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        identity.init(self.db)
        self.now = 1800000000
        self.enterContext(patch.object(identity.time, "time", side_effect=lambda: self.now))
        self.https = self.enterContext(patch.object(identity.http.client, "HTTPSConnection"))
        self.client = self.https.return_value
        self.result = self.client.getresponse.return_value
        self.result.status = 200
        self.result.read.side_effect = self._response
        self.reply = None
        self.outid = None
        self.ip = "192.0.2.2"

    def _query(self):
        method, target = self.client.request.call_args.args
        self.assertEqual(method, "POST")
        self.assertEqual(self.client.request.call_args.kwargs["body"], b"")
        headers = self.client.request.call_args.kwargs["headers"]
        self.assertEqual(headers["host"], pnvs.HOST)
        self.assertEqual(headers["x-acs-version"], "2017-05-25")
        self.assertRegex(headers["Authorization"], r"^ACS3-HMAC-SHA256 Credential=isolated-pnvs-key,.*Signature=[0-9a-f]{64}$")
        self.assertNotIn(self.config["MEMBRANE_PNVS_ACCESS_KEY_SECRET"], str(headers))
        params = dict(parse_qsl(urlsplit(target).query))
        return headers["x-acs-action"], params

    def _response(self, limit):
        action, args = self._query()
        if self.reply is not None:
            response = self.reply(args)
        elif action == "SendSmsVerifyCode":
            self.outid = args["OutId"]
            response = {"Code": "OK", "Success": True, "Model": {"BizId": "test", "OutId": self.outid}}
        else:
            self.assertEqual(action, "CheckSmsVerifyCode")
            valid = args["VerifyCode"] == self.digits and args["OutId"] == self.outid
            response = {"Code": "OK", "Success": True,
                        "Model": {"OutId": args["OutId"], "VerifyResult": "PASS" if valid else "UNKNOWN"}}
        return json.dumps(response).encode()

    def api(self, op, status=200, **data):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            actual, reply, cookie = identity.handle(self.db, "/api/auth/" + op, data, None, self.ip)
        self.assertEqual(actual, status)
        if status != 200:
            self.assertIsNone(cookie)
        for private in (self.phone, self.digits, self.password, "only-for-a-unit-test", self.outid):
            if private:
                self.assertNotIn(private, str(reply))
        return reply, cookie

    def send(self, purpose="register", status=200, phone=None):
        return self.api("send", status, phone=phone or self.phone, purpose=purpose)

    def register(self, status=200, code=None, phone=None):
        return self.api("register", status, phone=phone or self.phone, name="测试人员", code=code or self.digits,
                        password=self.password, role="staff")

    def test_denied_does_not_expose_provider_internals_or_retry(self):
        self.result.status = 403
        self.reply = lambda args: {"Code": "Forbidden.NoPermission", "Message": self.phone}
        result, _ = self.send(status=503)
        self.assertEqual(result, {"error": "短信服务授权异常，请联系项目组"})
        self.assertEqual(self.https.call_count, 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM auth_codes").fetchone()[0], 0)

    def test_configuration_and_region_are_explicit(self):
        self.assertTrue(self.api("me")[0]["smsEnabled"])
        for key in tuple(self.config):
            if key == "MEMBRANE_SMS_DAILY_LIMIT":
                continue
            with patch.dict(self.config, {key: ""}):
                self.assertFalse(self.api("me")[0]["smsEnabled"])
                self.send(status=503)
        for phone in ("+1 12345678901", "+86123", "008613900000000", "+86+8613900000000",
                      "13900000000,13900000001", "１３９００００００００"):
            self.send(status=400, phone=phone)
        self.send("reset", 400)
        self.https.assert_not_called()

    def test_register_login_and_same_identity(self):
        self.send(phone="+86 " + self.phone)
        self.https.assert_called_once_with("dypnsapi.aliyuncs.com", timeout=4)
        action, args = self._query()
        self.assertEqual(action, "SendSmsVerifyCode")
        self.assertEqual(args["PhoneNumber"], self.phone)
        self.assertEqual(json.loads(args["TemplateParam"]), {"code": "##code##", "min": "5"})
        self.assertEqual(args["SignName"], self.config["MEMBRANE_PNVS_SIGN_NAME"])
        self.assertEqual(args["TemplateCode"], self.config["MEMBRANE_PNVS_TEMPLATE_CODE"])
        self.assertEqual(args["ReturnVerifyCode"], "false")
        self.assertNotIn("SchemeName", args)
        self.assertNotIn("VerifyCode", args)
        for field, value in dict(CodeType=1, ValidTime=300, CodeLength=6, CountryCode=86,
                                 DuplicatePolicy=1, AutoRetry=0, Interval=60).items():
            self.assertEqual(args[field], str(value))
        nonce = self.outid
        self.send("login", 429)
        self.register(401, "343434")
        reply, cookie = self.register()
        action, params = self._query()
        self.assertEqual(action, "CheckSmsVerifyCode")
        self.assertEqual(params, dict(PhoneNumber=self.phone, CountryCode="86", VerifyCode=self.digits,
                                      OutId=nonce))
        self.assertEqual(reply["user"]["role"], "applicant")
        self.assertEqual(identity.user(self.db, cookie), reply["user"])
        self.register(401)
        self.assertEqual(self.https.call_count, 3)
        self.now += 60
        self.send("login")
        self.assertNotEqual(self.outid, nonce)
        self.register(401)
        logged, _ = self.api("login", phone="+86" + self.phone, code=self.digits)
        self.assertEqual(logged, reply)
        self.api("login", 401, phone=self.phone, code=self.digits)
        self.assertEqual(self.https.call_count, 5)
        self.config["MEMBRANE_SMS_ENABLED"] = "0"
        logged, _ = self.api("login", account="+86" + self.phone, password=self.password)
        self.assertEqual(logged, reply)
        self.assertEqual(self.https.call_count, 5)
        persisted = "\n".join(self.db.iterdump())
        for text in (self.phone, self.password, "only-for-a-unit-test"):
            self.assertNotIn(text, persisted)

    def test_local_gate_blocks_wrong_purpose_other_number_and_expired_code(self):
        self.send()
        self.api("login", 401, phone=self.phone, code=self.digits)
        self.register(401, phone="13900000001")
        self.now += 300
        self.register(401)
        self.assertEqual(self.https.call_count, 1)

    def test_replacement_and_provider_switch(self):
        self.send("login")
        self.now += 60
        self.send()
        self.api("login", 401, phone=self.phone, code=self.digits)
        with patch.dict(self.config, MEMBRANE_PNVS_ACCESS_KEY_ID="other-key"):
            self.register(401)
        with patch.dict(self.config, MEMBRANE_SMS_PROVIDER="dysms", MEMBRANE_SMS_ACCESS_KEY_ID="another",
                        MEMBRANE_SMS_ACCESS_KEY_SECRET="other-test", MEMBRANE_SMS_SIGN_NAME="测试",
                        MEMBRANE_SMS_TEMPLATE_CODE="SMS_11"):
            self.register(401)
        self.assertEqual(self.https.call_count, 2)

    def test_invalid_code_lockout(self):
        self.send()
        for attempt in range(5):
            self.register(401, code="111111")
        self.register(401)
        self.assertEqual(self.https.call_count, 6)

    def test_incomplete_success_or_wrong_outid_fails_closed(self):
        for model in ({"VerifyResult": "PASS", "OutId": "wrong"},
                      {"VerifyResult": "PASS"}, {"VerifyResult": "unknown"}, {}):
            self.send()
            self.reply = lambda args: {"Code": "OK", "Success": True, "Model": model}
            self.register(503)
            self.register(401)
            self.reply = None
            self.now += 60
        self.assertFalse(self.db.execute("SELECT 1 FROM auth_users").fetchone())

    def test_external_failure_not_retried_or_refunded(self):
        self.config["MEMBRANE_SMS_DAILY_LIMIT"] = "2"
        self.client.request.side_effect = TimeoutError
        self.send(status=503)
        self.assertEqual(self.client.request.call_count, 1)
        self.now += 60
        self.client.request.side_effect = None
        self.reply = lambda args: {"Code":"ERROR", "Success":False, "Message":"sensitive"}
        self.send(status=503)
        self.now += 60
        self.send(status=429, phone="13900000001")
        self.assertEqual(self.client.request.call_count, 2)
        self.assertFalse(self.db.execute("SELECT 1 FROM auth_codes").fetchone())
        self.now += 86400
        self.reply = None
        self.send()

    def test_daily_cap_and_cross_identity_rate(self):
        self.config.pop("MEMBRANE_SMS_DAILY_LIMIT")
        self.assertEqual(identity._daily_limit(), 20)
        self.config["MEMBRANE_SMS_DAILY_LIMIT"] = "50"
        self.assertEqual(identity._daily_limit(), 20)
        self.config["MEMBRANE_SMS_DAILY_LIMIT"] = "3"
        for i in range(3):
            self.ip = f"192.0.2.{i}"
            self.send(phone=f"1390000000{i}")
        self.send(status=429, phone="13900000004")
        self.assertEqual(self.https.call_count, 3)

    def test_provider_schemes_match_in_both_requests(self):
        self.config["MEMBRANE_PNVS_REGISTER_SCHEME"] = "测试注册"
        self.send(status=503)
        self.config["MEMBRANE_PNVS_LOGIN_SCHEME"] = "测试注册"
        self.send(status=503)
        self.config["MEMBRANE_PNVS_LOGIN_SCHEME"] = "测试登录"
        self.send()
        self.assertEqual(self._query()[1]["SchemeName"], "测试注册")
        self.register(401, "111111")
        self.assertEqual(self._query()[1]["SchemeName"], "测试注册")
        self.now += 60
        self.send("login")
        self.assertEqual(self._query()[1]["SchemeName"], "测试登录")
        self.api("login", 401, phone=self.phone, code="111111")
        self.assertEqual(self._query()[1]["SchemeName"], "测试登录")


if __name__ == "__main__":
    unittest.main()
