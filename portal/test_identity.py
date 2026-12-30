"""Isolated tests. No production database, network calls or credentials."""
import io
import json
import os
import sqlite3
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import identity as service


class TestPortalIdentity(unittest.TestCase):
    account = "Sample_1"
    phone = "13900000000"
    password = "示例 密码-long-#2026"
    name = "示例成员"

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.addCleanup(self.db.close)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            service.init(self.db)
            service.init(self.db)
            self.assertTrue(self.db.in_transaction)
        self.now = 1_800_000_000
        self.ip = "192.0.2.1"
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.enterContext(patch.object(service.time, "time", side_effect=lambda: self.now))
        self.transport = self.enterContext(patch.object(service.http.client, "HTTPSConnection"))
        self.client = self.transport.return_value
        self.response = self.client.getresponse.return_value
        self.response.status = 200
        self.response.read.return_value = b'{"Code":"OK"}'
        self.body = dict(account=self.account, name=self.name, password=self.password)
        self.login = dict(account=self.account, password=self.password)

    @staticmethod
    def enable_sms():
        os.environ.update(MEMBRANE_SMS_ENABLED="1", MEMBRANE_PHONE_KEY="test-only." * 5,
                          MEMBRANE_SMS_ACCESS_KEY_ID="unit-test-id",
                          MEMBRANE_SMS_ACCESS_KEY_SECRET="unit-test-secret",
                          MEMBRANE_SMS_SIGN_NAME="测试签名",
                          MEMBRANE_SMS_TEMPLATE_CODE="SMS_TEST")

    def api(self, action, status=200, body=None, token=None):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            ret, info, new = service.handle(self.db, "/api/auth/" + action, body or {}, token, self.ip)
        self.assertEqual(ret, status, info)
        self.assertNotIn(self.password, str(info))
        self.assertNotIn(self.phone, str(info))
        if status != 200:
            self.assertIsNone(new)
            self.assertTrue(info["error"])
        return info, new

    def send(self, purpose="register", status=200, phone=None):
        return self.api("send", status, {"phone": phone or self.phone, "purpose": purpose})

    def submitted_code(self, phone=None):
        method, target = self.client.request.call_args.args
        self.assertEqual(method, "POST")
        query = parse_qs(urlsplit(target).query)
        self.assertEqual(query["PhoneNumbers"], [phone or self.phone])
        self.assertEqual(query["SignName"], ["测试签名"])
        self.assertEqual(query["TemplateCode"], ["SMS_TEST"])
        return json.loads(query["TemplateParam"][0])["code"]

    def enroll_phone(self):
        self.enable_sms()
        self.send()
        code = self.submitted_code()
        payload = dict(name=self.name, phone=self.phone, password=self.password, code=code)
        return self.api("register", body=payload)

    def test_explicit_phone_registration_password_and_sms(self):
        self.enable_sms()
        self.send("login")
        fields = dict(phone=self.phone, code=self.submitted_code(), intent="login")
        self.api("phone", 401, fields)
        self.assertEqual(self.db.execute("SELECT count(*) FROM auth_users").fetchone()[0], 0)
        self.now += 61
        self.send()
        fields.update(code=self.submitted_code(), intent="register", newPassword=self.password)
        self.api("phone", 401, {**fields, "intent": "login"})
        self.api("phone", 400, {**fields, "role": "staff"})
        profile, old = self.api("phone", body=fields)
        self.assertEqual(profile["user"]["role"], "applicant")
        pwd = dict(account=self.phone, password=self.password)
        self.assertEqual(self.api("login", body=pwd)[0], profile)
        self.now += 61
        self.send()
        self.api("phone", 409, {**fields, "code": self.submitted_code(), "newPassword": self.password + "2"})
        self.assertEqual(self.api("login", body=pwd)[0], profile)
        self.now += 61
        self.send("login")
        fields.update(intent="login", code=self.submitted_code(), newPassword=self.password + "3")
        self.assertEqual(self.api("phone", body=fields)[0], profile)
        self.assertIsNone(service.user(self.db, old))
        self.api("login", 401, pwd)
        self.assertEqual(self.api("login", body={**pwd, "password": fields["newPassword"]})[0], profile)

    def test_phone_without_password_is_separate_from_staff(self):
        self.enable_sms()
        self.send()
        fields = dict(phone=self.phone, code=self.submitted_code(), intent="register")
        profile, _ = self.api("phone", body=fields)
        self.now += 61
        self.send("login")
        fields.update(code=self.submitted_code(), intent="login")
        self.assertEqual(self.api("phone", body=fields)[0], profile)
        self.api("phone", 401, fields)
        for role in ("staff", "expert"):
            with self.db:
                self.db.execute("UPDATE auth_users SET role=?", (role,))
            self.now += 3601
            self.send("login")
            fields["code"] = self.submitted_code()
            self.api("phone", 403, {**fields, "newPassword": self.password})
            self.api("phone", 401, fields)
            self.now += 61
            self.send("login")
            self.api("login", 403, dict(phone=self.phone, code=self.submitted_code()))

    def test_register_login_rotate_logout_expire(self):
        info, token = self.api("register", body={**self.body, "role": "staff", "id": "inject"})
        who = info["user"]
        self.assertEqual(set(who), {"name", "role", "id"})
        self.assertEqual(who["role"], "applicant")
        self.assertNotEqual(who["id"], "inject")
        self.assertEqual(self.api("me", token=token)[0]["user"], who)
        self.api("register", 409, {**self.body, "account": self.account.lower()})
        self.api("login", 401, {**self.login, "password": self.password[:-1]})
        info, token2 = self.api("login", body={**self.login, "account": "sAmPlE_1"}, token=token)
        self.assertIsNone(service.user(self.db, token))
        self.assertEqual(info["user"], who)
        self.assertEqual(self.api("logout", token=token2)[1], "")
        self.assertIsNone(service.user(self.db, token2))
        _, token3 = self.api("login", body=self.login)
        dump = "\n".join(self.db.iterdump())
        for value in (self.password, token3, self.ip):
            self.assertNotIn(value, dump)
        self.now += service.SESSION_SECONDS
        self.assertIsNone(self.api("me", token=token3)[0]["user"])

    def test_center_roles_and_disable(self):
        for role in ("staff", "expert"):
            with self.db:
                service._create(self.db, "a:" + role, self.name, role, self.password, self.now)
            credentials = dict(account=role, password=self.password)
            info, token = self.api("login", body=credentials)
            self.assertEqual(info["user"]["role"], role)
            uid = info["user"]["id"]
            with self.db:
                self.db.execute("UPDATE auth_users SET enabled=0 WHERE id=?", (uid,))
            self.assertIsNone(service.user(self.db, token))
            self.api("login", 401, credentials)
            with self.db:
                self.db.execute("UPDATE auth_users SET enabled=1 WHERE id=?", (uid,))
            self.assertIsNone(service.user(self.db, token))
            _, fresh = self.api("login", body=credentials)
            with self.db:
                self.db.execute("UPDATE auth_users SET role='applicant' WHERE id=?", (uid,))
            self.assertIsNone(service.user(self.db, fresh))

    def test_cli_rejects_redirected_input(self):
        args = ["identity.py", "--db", ":memory:", "--name", "测试人员",
                "--account", "operator", "--role", "staff"]
        with patch.object(service.sys, "argv", args), patch.object(service.sys, "stdin", io.StringIO()), \
                patch.object(service.sys, "stderr", io.StringIO()), \
                patch.object(service.getpass, "getpass") as prompt, self.assertRaises(SystemExit):
            service.main()
        prompt.assert_not_called()

    def test_phone_is_reserved_and_invalid_input_fails_closed(self):
        for account in (self.phone, "a1", "员工编号", "bad name", "-name", None,
                        ["foo"], {"bad": 1}, "abc\udfff", "1" * 32):
            self.api("register", 400, {**self.body, "account": account})
        for password in ("123", " " * 15, "x" * 129, None, []):
            self.api("register", 400, {**self.body, "password": password})
        self.api("register", 400, {**self.body, "phone": self.phone})
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM auth_users").fetchone()[0], 0)
        self.api("register", body=self.body)
        os.environ["MEMBRANE_ACCOUNT_REGISTRATION"] = "0"
        self.assertFalse(self.api("me")[0]["registrationEnabled"])
        self.api("register", 403, {**self.body, "account": "other"})
        self.api("login", body=self.login)
        self.api("reset-password", 404)
        self.transport.assert_not_called()

    def test_login_failure_throttle_and_expiration(self):
        for i in range(8):
            self.ip = f"192.0.2.{i}"
            self.api("login", 401, self.login)
        self.api("login", 429, self.login)
        self.now += 300
        self.api("login", 401, self.login)

    def test_unconfigured_never_calls_provider(self):
        self.assertFalse(self.api("me")[0]["smsEnabled"])
        self.send(status=503)
        self.enable_sms()
        for key in (*["MEMBRANE_SMS_" + k for k in service.SMS_SETTINGS],
                    "MEMBRANE_SMS_ENABLED", "MEMBRANE_PHONE_KEY"):
            with patch.dict(os.environ, {key: ""}):
                self.assertFalse(self.api("me")[0]["smsEnabled"])
                self.send(status=503)
        for invalid in ("-1", "0", "51", "500", "oops"):
            with patch.dict(os.environ, MEMBRANE_SMS_DAILY_LIMIT=invalid):
                self.send(status=503)
        self.transport.assert_not_called()

    def test_verified_registration_and_login(self):
        os.environ["MEMBRANE_ACCOUNT_REGISTRATION"] = "0"
        info, _ = self.enroll_phone()
        self.transport.assert_called_once_with("dysmsapi.aliyuncs.com", timeout=4)
        headers = self.client.request.call_args.kwargs["headers"]
        self.assertEqual(headers["x-acs-action"], "SendSms")
        self.assertEqual(headers["x-acs-version"], "2017-05-25")
        self.assertRegex(headers["Authorization"], r"^ACS3-HMAC-SHA256 Credential=unit-test-id,.*Signature=[a-f0-9]{64}$")
        self.assertNotIn("unit-test-secret", str(headers))
        self.assertEqual(info["user"]["role"], "applicant")
        self.assertEqual(self.api("login", body=dict(account=self.phone, password=self.password))[0], info)
        self.now += 60
        self.send("login")
        payload = dict(phone=self.phone, code=self.submitted_code())
        self.assertEqual(self.api("login", body=payload)[0], info)
        self.api("login", 401, payload)
        self.assertNotIn(self.phone, "\n".join(self.db.iterdump()))
        self.now += 60
        self.send()
        self.api("register", 409, dict(name="另一人", phone=self.phone,
                                       password=self.password, code=self.submitted_code()))
        os.environ["MEMBRANE_SMS_ENABLED"] = "0"
        self.assertEqual(self.api("login", body=dict(account=self.phone, password=self.password))[0], info)
        os.environ["MEMBRANE_SMS_ENABLED"] = "1"
        os.environ["MEMBRANE_PHONE_KEY"] = "a-different-test-key" * 3
        self.assertFalse(self.api("me")[0]["smsEnabled"])
        self.send(status=503)

    def test_codes_bound_to_intent_phone_expiry_replacement_and_attempt_limit(self):
        self.enable_sms()
        with patch.object(service.secrets, "randbelow", side_effect=[52, 8, 23]):
            self.send()
            self.assertEqual(self.submitted_code(), "000052")
            self.api("login", 401, dict(phone=self.phone, code="000052"))
            payload = dict(name=self.name, password=self.password, phone=self.phone, code="000052")
            self.api("register", 401, {**payload, "phone": "13900000001"})
            self.now += 60
            self.send()
            self.assertEqual(self.submitted_code(), "000008")
            for _ in range(5):
                self.api("register", 401, payload)
            self.api("register", 401, {**payload, "code": "000008"})
            self.now += 60
            self.send()
            self.now += service.OTP_SECONDS
            self.api("register", 401, {**payload, "code": "000023"})
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM auth_codes").fetchone()[0], 0)

    def test_provider_error_is_not_success_and_does_not_retry(self):
        self.enable_sms()
        self.response.read.return_value = b'{"Code":"isv.BUSINESS_LIMIT_CONTROL"}'
        self.send(status=503)
        self.assertEqual(self.client.request.call_count, 1)
        self.now += 60
        self.client.request.side_effect = TimeoutError
        self.send(status=503)
        self.assertEqual(self.client.request.call_count, 2)
        self.now += 60
        self.client.request.side_effect = None
        self.response.status = 500
        self.send(status=503)
        self.assertEqual(self.client.request.call_count, 3)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM auth_codes").fetchone()[0], 0)

    def test_sms_global_budget_and_cooldown(self):
        self.enable_sms()
        os.environ["MEMBRANE_SMS_DAILY_LIMIT"] = "2"
        self.send()
        self.ip = "192.0.2.11"
        self.send("login", 429)
        self.now += 60
        self.send()
        self.now += 60
        self.send(status=429, phone="13900000001")
        self.assertEqual(self.client.request.call_count, 2)
        self.now += 86400
        self.send()
        self.assertEqual(self.client.request.call_count, 3)

    def test_ip_send_threshold_and_validation(self):
        self.enable_sms()
        for phone in ("+8613900000000", "123", "+123", "１３０００００００００"):
            self.send(status=400, phone=phone)
        self.send("rebind", 400)
        self.transport.assert_not_called()
        for i in range(10):
            self.send(phone=f"1390000000{i}")
        self.send(status=429, phone="13900000010")
        self.assertEqual(self.client.request.call_count, 10)


if __name__ == "__main__":
    unittest.main()
