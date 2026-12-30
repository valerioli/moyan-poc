"""No outbound SMS or persistent files. Synthetic PNVS provider, isolated SQLite."""
import os
import sqlite3
import unittest
from unittest.mock import patch

import identity
import pnvs


class PhoneAutoTests(unittest.TestCase):
    phone = "13900000000"
    code = "026831"

    def setUp(self):
        env = dict(MEMBRANE_ACCOUNT_REGISTRATION="0", MEMBRANE_SMS_PROVIDER="pnvs",
                   MEMBRANE_SMS_ENABLED="1", MEMBRANE_PHONE_KEY="synthetic-key" * 4,
                   MEMBRANE_PNVS_ACCESS_KEY_ID="test", MEMBRANE_PNVS_ACCESS_KEY_SECRET="isolated",
                   MEMBRANE_PNVS_SIGN_NAME="测试", MEMBRANE_PNVS_TEMPLATE_CODE="100001",
                   MEMBRANE_SMS_DAILY_LIMIT="4")
        self.enterContext(patch.object(os, "environ", env))
        self.enterContext(patch.object(identity.http.client, "HTTPSConnection",
                                       side_effect=AssertionError("Unexpected network request")))
        self.send = self.enterContext(patch.object(pnvs, "send", return_value=True))
        self.check = self.enterContext(patch.object(pnvs, "verify",
                                                    side_effect=lambda *args: args[-1] == self.code))
        self.now = 1_800_000_000
        self.enterContext(patch.object(identity.time, "time", side_effect=lambda: self.now))
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.execute("PRAGMA foreign_keys=ON")
        identity.init(self.db)
        identity.init(self.db)

    def request(self, route, expected=200, token=None, **data):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            status, result, next_token = identity.handle(
                self.db, "/api/auth/" + route, data, token, "192.0.2.3")
        self.assertEqual(status, expected, result)
        self.assertNotIn(self.phone, str(result))
        if expected >= 400:
            self.assertIsNone(next_token)
        return result.get("user"), next_token

    def signin(self):
        self.request("send", phone=self.phone, purpose="login")
        return self.request("phone", phone="+86" + self.phone, code=self.code)

    def count(self):
        return self.db.execute("SELECT COUNT(*) FROM auth_users").fetchone()[0]

    def test_one_send_create_reuse_and_no_mobile_exposure(self):
        first, token = self.signin()
        self.assertEqual(first["role"], "applicant")
        self.assertEqual(first["name"], "项目联系人")
        self.assertEqual(first["profile"], dict(name="", org="", job=""))
        self.assertEqual(self.send.call_count, 1)
        self.assertEqual(self.check.call_count, 1)
        self.assertEqual(self.request("me", token=token)[0], first)
        self.request("phone", 401, phone=self.phone, code=self.code)
        self.assertEqual(self.check.call_count, 1)
        self.now += 61
        second, _ = self.signin()
        self.assertEqual(first, second)
        self.assertEqual(self.count(), 1)
        self.assertNotIn(self.phone, "\n".join(self.db.iterdump()))

    def test_missing_wrong_expired_or_wrong_purpose_code(self):
        self.request("phone", 400, phone=self.phone, password="not-a-login")
        self.request("phone", 400, phone=self.phone, code=self.code, role="staff")
        self.request("phone", 401, phone=self.phone, code=self.code)
        self.request("send", phone=self.phone, purpose="register")
        self.request("phone", 401, phone=self.phone, code=self.code)
        self.assertEqual(self.check.call_count, 0)
        self.now += 61
        self.request("send", phone=self.phone, purpose="login")
        self.request("phone", 401, phone=self.phone, code="999999")
        self.assertEqual(self.check.call_count, 1)
        self.now += 301
        self.request("phone", 401, phone=self.phone, code=self.code)
        self.assertEqual(self.count(), 0)

    def test_disabled_account_not_recreated(self):
        first, token = self.signin()
        with self.db:
            self.db.execute("UPDATE auth_users SET enabled=0 WHERE id=?", (first["id"],))
        self.now += 61
        self.request("send", phone=self.phone, purpose="login")
        self.request("phone", 403, phone=self.phone, code=self.code)
        self.request("phone", 401, phone=self.phone, code=self.code)
        self.assertIsNone(self.request("me", token=token)[0])
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.db.execute("SELECT enabled FROM auth_users").fetchone()[0], 0)

    def test_profile_partial_updates_clear_and_transaction(self):
        _, token = self.signin()
        filled, cookie = self.request("profile", token=token, name=" 甲 ", org="单位", job="联系人")
        self.assertIsNone(cookie)
        self.assertEqual(filled["name"], "甲")
        self.assertEqual(filled["profile"], {"name":"甲","org":"单位","job":"联系人"})
        self.assertEqual(identity.user(self.db, token)["name"], "甲")
        changed, _ = self.request("profile", token=token, org="联合小组")
        self.assertEqual(changed["profile"]["job"], "联系人")
        for invalid in (dict(name="x"*41), dict(job="y"*101), dict(org="z"*201), dict(name=[]),
                        dict(org="\r\n"), dict(name="乙", job=None), dict(id="other"), dict(role="staff")):
            self.request("profile", 400, token=token, **invalid)
            self.assertEqual(self.request("me", token=token)[0], changed)
        self.db.execute("BEGIN IMMEDIATE")
        identity.handle(self.db, "/api/auth/profile", {"name":"回滚"}, token, "192.0.2.3")
        self.db.rollback()
        self.assertEqual(self.request("me", token=token)[0], changed)
        self.now += 61
        self.assertEqual(self.signin()[0], changed)
        cleared, _ = self.request("profile", token=token, name="")
        self.assertEqual(cleared["name"], "项目联系人")
        self.assertEqual(cleared["profile"]["name"], "")
        self.assertEqual(cleared["profile"]["org"], "联合小组")

    def test_profile_restricted_to_current_applicant(self):
        self.request("profile", 401, name="某人")
        for role in ("staff", "expert", "applicant"):
            with self.db:
                actor = identity._create(self.db, "a:" + role, "原用户", role, "example-password", self.now)
                _, _, cookie = identity._issue(self.db, actor, "", self.now)
            original, _ = self.request("me", token=cookie)
            self.assertNotIn("profile", original)
            if role == "applicant":
                updated, _ = self.request("profile", token=cookie, job="申请人")
                self.assertEqual(updated["profile"]["name"], "原用户")
            else:
                self.request("profile", 403, token=cookie, name="变更")
                self.assertEqual(self.request("me", token=cookie)[0], original)


if __name__ == "__main__":
    unittest.main()
