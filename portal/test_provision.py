r"""Checks use a disposable directory under the system temp folder. No live account path."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import identity
import provision
import server


class IsolatedAccess(unittest.TestCase):
    def setUp(self):
        scratch = Path(tempfile.gettempdir())
        self.enterContext(patch.multiple(server, ORIGINS=set(), SETUP=None, CIPHER=None, DB=None))
        self.enterContext(patch.dict(os.environ, {"MEMBRANE_SMS_ENABLED": "0"}))
        folder = self.enterContext(tempfile.TemporaryDirectory(dir=scratch, prefix="mem-test-provision-"))
        self.target = Path(folder) / "private"

    def test_existing_directory_untouched(self):
        self.target.mkdir(mode=0o700)
        (self.target / "accounts.json").write_bytes(b"sentinel")
        with patch.object(server, "init") as init:
            self.assertFalse(provision.provision(self.target))
            init.assert_not_called()
        self.assertTrue((self.target / "accounts.json").read_bytes() == b"sentinel")

    def test_failure_does_not_publish(self):
        with patch.object(provision, "_accounts", side_effect=RuntimeError("stop")):
            with self.assertRaises(RuntimeError):
                provision.provision(self.target)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.target.parent.iterdir()))

    def test_real_logins_teams_versions_reports_and_scope(self):
        log = io.StringIO()
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            self.assertTrue(provision.provision(self.target))
        self.assertFalse(log.getvalue())

        def snapshot():
            return {p.relative_to(self.target): hashlib.sha256(p.read_bytes()).digest()
                    for p in self.target.rglob("*") if p.is_file()}

        before = snapshot()
        self.assertFalse(provision.provision(self.target))
        self.assertTrue(before == snapshot())
        accounts = json.loads((self.target / "accounts.json").read_text("utf8"))
        page = (self.target / "accounts.html").read_text("utf8")
        self.assertEqual(set(accounts), {"staff", "applicant", "tech", "invest"})
        self.assertEqual(len({a["password"] for a in accounts.values()}), 4)
        self.assertEqual(len({a["account"] for a in accounts.values()}), 4)
        self.assertNotIn("<script", page)
        self.assertIsNone(server.init(self.target / "data", [provision.ORIGIN]))
        db = self.enterContext(contextlib.closing(server.connect()))
        db.execute("BEGIN IMMEDIATE")
        self.assertEqual(db.execute("SELECT count(*) FROM auth_sessions").fetchone()[0], 0)
        self.assertEqual(db.execute("SELECT count(*) FROM invites").fetchone()[0], 0)
        self.assertEqual(db.execute("SELECT count(*) FROM auth_users WHERE enabled=1").fetchone()[0], 4)
        self.assertEqual(db.execute("SELECT count(*) FROM portfolio").fetchone()[0], 0)
        self.assertEqual(db.execute("SELECT count(*) FROM permits").fetchone()[0], 0)
        sessions, views = {}, {}

        def request(key, path, code=200, **args):
            status, response, _ = server.call(db, "/api/" + path, args, sessions[key],
                                               "127.0.0.1", True)
            self.assertEqual(status, code, path)
            return response

        for key, account in accounts.items():
            self.assertEqual(set(account), {"account", "password", "name"})
            self.assertTrue(len(account["password"]) >= 22 and account["password"] in page)
            with patch.object(server,"EXPERIENCE",True), patch("sms_local.apply"):
                status, info, cookie = server.call(db, "/api/auth/login", {**account,"experienceAccess":True}, "", "127.0.0.1", True)
            self.assertEqual(status, 200)
            self.assertEqual(info["user"]["role"], key if key in ("staff", "applicant") else "expert")
            self.assertEqual(info["user"]["name"], account["name"])
            sessions[key] = cookie
            rows = request(key, "projects/list")["projects"]
            views[key] = {p["id"]: p for p in rows}
        self.assertEqual(len(views["staff"]), 7)
        registrations = [p["registration"] for p in views["staff"].values()]
        self.assertTrue(all(r["confirmed"] for r in registrations))
        self.assertEqual(sum(r["noCompany"] for r in registrations), 4)
        for role in ("tech", "invest"):
            self.assertTrue(all("registration" not in p for p in views[role].values()))
        self.assertEqual({p["stage"] for p in views["staff"].values()}, set(range(1, 6)))
        self.assertTrue(all(len(p["team"]) >= 2 and "模拟" in p["title"] for p in views["staff"].values()))
        self.assertEqual(len(views["applicant"]), 3)
        self.assertEqual(len({p["org"] for p in views["applicant"].values()}), 1)
        self.assertTrue(all("grade" not in p and "review" not in p for p in views["applicant"].values()))
        self.assertFalse(views["tech"].keys() & views["invest"].keys())
        for expert in ("tech", "invest"):
            self.assertTrue(any(not p["grade"] for p in views[expert].values()))
            for pid in views[expert]:
                self.assertEqual(views[expert][pid]["expertId"], identity.user(db, sessions[expert])["id"])
        for pid, project in views["staff"].items():
            staff_detail = request("staff", "projects/get", id=pid)["project"]
            self.assertEqual([e["kind"] for e in staff_detail["events"]].count("advance"), project["stage"] - 1)
            docs = request("staff", "files/list", id=pid)["files"]
            self.assertTrue(any(f["kind"] == "bp" for f in docs))
            if project["stage"] == 5:
                self.assertEqual({f["kind"] for f in docs}, {"bp", "tech", "market"})
                self.assertTrue(project["tech"] == project["market"] == "done")
                for doc in docs:
                    raw, _ = request("applicant", "files/open", id=pid, fid=doc["id"])
                    self.assertIn("模拟", raw.decode())
                    self.assertEqual(hashlib.sha256(raw).hexdigest(), doc["digest"])
                    page_data = request("staff", "files/pages", id=pid, fid=doc["id"])["pages"]
                    self.assertEqual(page_data[0]["text"], raw.decode())
            for who in ("applicant", "tech", "invest"):
                if pid not in views[who]:
                    request(who, "projects/get", 404, id=pid)
                    with self.assertRaises(server.Denied):
                        request(who, "files/open", id=pid, fid=docs[0]["id"])
        for expert in ("tech", "invest"):
            p = next(iter(views[expert].values()))
            data = dict(id=p["id"], version=p["version"], grade="service", text="测试复核")
            request("staff", "projects/review", 409, **{**data,"version":views["staff"][p["id"]]["version"]})
            request(expert, "projects/review", **data)
        back = next(p for p in views["applicant"].values() if p["status"] == "returned")
        self.assertTrue(back["request"])
        saved = request("applicant", "projects/save", id=back["id"], version=back["version"],
                        summary=back["summary"] + "测试补充")["project"]
        resubmitted = request("applicant", "projects/submit", id=back["id"], version=saved["version"])["project"]
        self.assertEqual(resubmitted["revision"], 2)
        self.assertEqual(resubmitted["status"], "submitted")
        db.rollback()


if __name__ == "__main__":
    unittest.main()
