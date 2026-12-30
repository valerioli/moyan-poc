'''Local checks for the public-only source pipeline. No live traffic.'''
import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import unquote_plus

import research_sources as rs


class PublicScope(unittest.TestCase):
    def setUp(self):
        self.env = {}
        settings = patch.object(rs.os, "getenv", self.env.get)
        settings.start()
        self.addCleanup(settings.stop)

    def test_only_approved_keywords_leave_the_workspace(self):
        p = dict(title="InternalProjectSecret", org="Example Company", summary="某负责人姓名，私人配方")
        pages = [dict(text="0001234567890 CN12345678B https://127.0.0.1/secrets 乙醇渗透汽化沸石分子筛膜")]
        q = rs.plan(p, pages)
        self.assertIn("pervaporation", q["en"])
        self.assertIn("ethanol", q["en"])
        self.assertNotEqual(q["en"], rs.plan(p, [dict(text="异丙醇渗透汽化沸石分子筛膜")])["en"])
        self.assertFalse(q["companies"] or q["patents"])
        calls = rs._searches(q)
        body = unquote_plus(unquote_plus(json.dumps(calls, ensure_ascii=False)))
        for secret in ("私人配方", "InternalProjectSecret", "Example Company", "0001234567890", "CN12345678B", "127.0.0.1"):
            self.assertNotIn(secret, body)
        self.assertTrue(all(rs._safe(i["url"]) for i in calls))

    def test_approved_set_is_narrow(self):
        q = rs.plan({}, [], {"patents": ["CN12345678B", "../a", "US1111111A", "https://example.com"],
                             "companies": ["公司甲", "foo://internal/"],
                             "people": [{"name": "张某", "org": "高校甲"}, {"name": "李某"}],
                             "terms": ["公开术语", "0001234567890", "https://evil.com", "localhost/"]})
        self.assertEqual(q["patents"], ["CN12345678B", "US1111111A"])
        self.assertEqual(q["companies"], ["公司甲"])
        self.assertEqual(q["terms"], ["公开术语"])
        self.assertEqual(q["people"], [{"name": "张某", "org": "高校甲"}])

    def test_untrusted_redirects_and_links(self):
        for url in ["file:///etc/passwd", "http://localhost", "https://127.0.0.1/path",
                    "https://api.crossref.org:80/works", "https://user@www.m-chemical.co.jp/",
                    "https://patents.google.com.evil.org/patent", "https://localhost:9999/",
                    "https://test.edu.cn/x?redirect=https://localhost", "https://www.example.com/",
                    "https://www.jiuwu.com/%2e%2e/demo", "https://api.crossref.org/#fragment"]:
            self.assertFalse(rs._safe(url), url)
        self.assertIsNone(rs._NoRedirect().redirect_request(None, None, 302, None, {}, "https://127.0.0.1"))
        hit = b'<rss><link>https://www.jiuwu.com/example</link><link>https://127.0.0.1/path</link></rss>'
        rows = rs._web_hits(dict(key="rss", source="test", query="synthetic"), hit)
        self.assertEqual([r["url"] for r in rows], ["https://www.jiuwu.com/example"])

    def test_published_number_must_match_download(self):
        valid = "https://patentimages.storage.googleapis.com/aa/bb/cc/dd12345678999/CN12345678B.pdf"
        self.assertTrue(rs._safe(valid))
        self.assertIsNone(rs._pdf_patent("CN12345679B", valid))
        self.assertIsNone(rs._pdf_patent("CN12345678B", valid + "?url=http://localhost"))
        self.assertIsNone(rs._pdf_patent("CN12345678B", valid.replace("googleapis", "foo")))
        self.assertIsNone(rs._pdf_patent("CN12345678B", valid.upper()))

    def test_no_online_requests_in_offline_or_no_scope(self):
        with tempfile.TemporaryDirectory() as path, patch.object(rs, "_get") as mock:
            a = rs.collect({"field": "双极膜电渗析"}, [], path, online=False)
            b = rs.collect({"field": "私有技术"}, [], path)
            c = rs.collect({"field": "纳滤膜"}, [], path, deadline=time.monotonic() - 1)
            self.assertEqual(a["items"] + b["items"] + c["items"], [])
            mock.assert_not_called()

    def test_same_name_different_institution_not_matched(self):
        q = rs.plan({}, [], {"people": [{"name": "张某", "org": "研究甲大学"}]})
        sample = dict(title=["A sample paper"], DOI="10.1111/example", author=[
            {"name": "张某", "affiliation": [{"name": "研究乙大学"}]},
            {"name": "李某", "affiliation": [{"name": "研究甲大学"}]}])
        row = dict(doi="10.1111/example", authorLookup=True)
        def parse():
            return rs._paper(row, json.dumps({"message": sample}).encode(), q)
        self.assertIsNone(parse())
        sample["author"][0]["affiliation"][0]["name"] = "研究甲大学"
        self.assertTrue(parse()["authorOrgMatch"])

    def test_publication_metadata_and_related_document(self):
        body = b'''<span itemprop="title">Zeolite pervaporation membranes</span>
        <span itemprop="status">Active</span><dd itemprop="publicationNumber">US1234567B1</dd>
        <dd itemprop="assigneeCurrent">Test University</dd>
        <section itemprop="claims"><div class="claim" num="1">An apparatus for ethanol dehydration.</div>
        <div class="claim" num="2">The apparatus according to claim 1.</div></section>
        <tr itemprop="similarDocuments"><span itemprop="publicationNumber">US7654321A</span>
        <td itemprop="title">Zeolite pervaporation membrane</td></tr>'''
        q = rs.plan({"field": "沸石膜渗透汽化"}, [], {"companies": ["Example Company"]})
        row = rs._patent_entry("US1234567B1", "US1234567B1", True)
        r = rs._patent(row, body, q)
        self.assertEqual(r["status"], "Active")
        self.assertEqual(r["owner"], "Test University")
        self.assertTrue(r["institution"])
        self.assertNotIn("according to", r["claim"])
        self.assertEqual(r["independentCount"], 1)
        tasks, docs = rs._expand([{**row, **r, "id": "source-1"}], q)
        self.assertEqual(docs[0]["code"], "US7654321A")
        self.assertEqual(docs[0]["parent"], "source-1")

    def test_distinct_archives_and_file_hashes(self):
        q = {"field": "渗透汽化乙醇脱水"}
        item = dict(title=["Ethanol dehydration by pervaporation"], DOI="10.1234/item")
        def fake(url, deadline, limit):
            if "/works/" in url:
                return json.dumps(dict(message=item)).encode()
            return json.dumps(dict(message=dict(items=[item, item]))).encode()
        def search(*args):
            return [dict(source="Crossref", query="ethanol dehydration", key="cr",
                         url="https://api.crossref.org/works?query.title=ethanol")]
        with tempfile.TemporaryDirectory() as path, patch.object(rs, "_get", fake), patch.object(rs, "_searches", search):
            events = []
            d = rs.collect(q, [], Path(path), events.append)
            self.assertEqual(len(d["items"]), 1)
            self.assertEqual(len(d["searches"]), 1)
            self.assertFalse(d["items"][0]["verified"])
            for row in d["items"] + d["searches"]:
                f = Path(path) / row["file"]
                self.assertEqual(hashlib.sha256(f.read_bytes()).hexdigest(), row["sha256"])
                self.assertEqual(json.loads(f.with_suffix(".meta.json").read_text("utf8"))["url"], row["url"])
            self.assertEqual(events[-1]["captured"], 1)
            self.assertEqual(json.loads((Path(path)/"research.json").read_text("utf8"))["items"], d["items"])

    def test_progress_cancellation_prevents_requests(self):
        def cancel(_):
            raise RuntimeError("withdrawn")

        with tempfile.TemporaryDirectory() as folder, patch.object(rs, "_get") as get:
            with self.assertRaisesRegex(RuntimeError, "withdrawn"):
                rs.collect(dict(title="双极膜电渗析"), [], folder, cancel)
            get.assert_not_called()

    def test_optional_services_disabled_without_switch_and_scope(self):
        self.env.update(QCC_APP_KEY="fake_app_key", QCC_SECRET_KEY="fake_secret", TAVILY_API_KEY="fake_other")
        scoped = {"companies": ["某测试企业有限公司"]}
        q = rs.plan(dict(title="双极膜电渗析"), [], scoped)
        self.assertEqual(rs._optional_calls(q, scoped), ([], []))
        self.env.update(MOYAN_ENABLE_TAVILY="1")
        self.assertEqual(rs._optional_calls(q, None), ([], []))
        self.assertEqual(rs._optional_calls(q, scoped)[1], [])
        self.env.update(MOYAN_ENABLE_QCC_735="1", MOYAN_ENABLE_TAVILY="0")
        self.assertEqual(rs._optional_calls(q, scoped)[0], [])
        self.env.update(MOYAN_ENABLE_TAVILY="1")
        with tempfile.TemporaryDirectory() as folder, patch.object(rs, "_optional_transport") as transport:
            rs.collect(dict(title="双极膜电渗析"), [], folder, online=False, approved=scoped)
            transport.assert_not_called()
        unscoped = {"companies": ["测试大学"], "terms": ["测试仓库"]}
        self.assertEqual(rs._optional_calls(rs.plan({}, [], unscoped), unscoped), ([], []))
        use_only = rs.plan({"title": "乙醇脱水"}, [], unscoped)
        self.assertEqual(rs._optional_calls(use_only, unscoped), ([], []))

    def test_optional_filters_charge_once_no_headers_or_personal_archive(self):
        self.env.update(MOYAN_ENABLE_QCC_735="1", MOYAN_ENABLE_TAVILY="1",
                        QCC_APP_KEY="fake_app_key", QCC_SECRET_KEY="fake_secret", TAVILY_API_KEY="fake_other")
        called = []
        name = "某测试企业有限公司"
        publisher = "https://www.dupont.com/products/example"

        def transport(host, path, headers, body, end):
            called.append(host)
            if host == "api.qichacha.com":
                self.assertIn("/ECIInfoVerify/GetInfo?", path)
                self.assertIn("searchKey=" + name, unquote_plus(path))
                self.assertIsNone(body)
                token = hashlib.md5(("fake_app_key" + headers["Timespan"] + "fake_secret").encode()).hexdigest().upper()
                self.assertEqual(headers["Token"], token)
                record = dict(Name=name, Status="存续", OperName="测试自然人", Address="不可归档字段",
                              ContactInfo={"Email": "secret@example.org"},
                              Partners=[dict(StockName="测试自然人"), dict(StockName="测试控股有限公司", StockPercent="48%")])
                return dict(Status="200", Result=record, Debug=headers)
            self.assertEqual((host, path), ("api.tavily.com", "/search"))
            self.assertEqual(headers["Authorization"], "Bearer fake_other")
            self.assertEqual(json.loads(body)["query"], "bipolar membrane electrodialysis")
            return dict(results=[dict(url=publisher, content="fake_secret"), dict(url=publisher),
                                 dict(url=publisher+"?url=private"), dict(url="https://127.0.0.1/")])

        with tempfile.TemporaryDirectory() as folder, patch.object(rs, "_optional_transport", transport), \
                patch.object(rs, "_searches", return_value=[]), patch.object(rs, "_expand", return_value=([], [])), \
                patch.object(rs, "_get", side_effect=ValueError("mock")) as get:
            d = rs.collect(dict(title="双极膜电渗析"), [], folder, approved=dict(companies=[name, "另一企业有限公司"]))
            self.assertCountEqual(called, ["api.qichacha.com", "api.tavily.com"])
            self.assertEqual(get.call_args.args[0], publisher)
            self.assertEqual(d["searches"][0]["urls"], [publisher])
            self.assertEqual(d["items"][0]["kind"], "registry")
            self.assertTrue(d["items"][0]["projection"])
            self.assertEqual(d["items"][0]["corporateShareholders"], [dict(name="测试控股有限公司", percent="48%")])
            for f in Path(folder).rglob("*.json"):
                text = json.dumps(json.loads(f.read_text("utf8")), ensure_ascii=False)
                for excluded in ("fake_other", "fake_app_key", "fake_secret", "Token", "Timespan", "Authorization",
                                 "测试自然人", "不可归档字段", "secret@example.org", "127.0.0.1"):
                    self.assertNotIn(excluded, text)

    def test_optional_failure_never_retries_or_records_private_url(self):
        self.env.update(MOYAN_ENABLE_QCC_735="1", QCC_APP_KEY="fake_app_key", QCC_SECRET_KEY="fake_secret")
        with tempfile.TemporaryDirectory() as folder, patch.object(rs, "_searches", return_value=[]), \
                patch.object(rs, "_expand", return_value=([], [])), patch.object(rs, "_optional_transport") as transport:
            transport.side_effect = TimeoutError("https://api.qichacha.com/?key=fake_app_key")
            d = rs.collect({}, [], folder, approved=dict(companies=["某测试企业有限公司"]))
            self.assertEqual(transport.call_count, 1)
            self.assertFalse(d["items"])
            self.assertTrue(d["errors"])
            self.assertNotIn("fake_app_key", json.dumps(d))
            transport.reset_mock()
            self.env.pop("QCC_APP_KEY")
            d = rs.collect({}, [], folder, approved=dict(companies=["某测试企业有限公司"]))
            transport.assert_not_called()
            self.assertTrue(d["errors"])

    def test_optional_subject_and_secret_echo_rejected(self):
        with self.assertRaises(ValueError):
            rs._registry_extract(dict(Status="200", Result=dict(Name="另一企业有限公司")), "本次测试有限公司")
        self.env.update(TAVILY_API_KEY="fake_tavily_key")
        response = dict(results=[dict(url="https://www.dupont.com/docs/fake_tavily_key")])
        request = dict(key="tavily", query="bipolar membrane", source="Tavily")
        with patch.object(rs, "_optional_transport", return_value=response), self.assertRaises(ValueError):
            rs._optional_fetch(request, time.monotonic() + 5)

    def test_scan_live_evidence_and_four_progress_ranges(self):
        def search(key):
            return dict(key=key, query="pervaporation", source=key, url="https://example.org/query/" + key)

        def doc(kind, key):
            return dict(kind=kind, query="pervaporation", source=kind, url="https://example.org/docs/" + key)

        def fake_get(url, deadline, limit):
            key = url.rsplit("/", 1)[-1]
            if key == "failed":
                raise ValueError("No usable content")
            return json.dumps(dict(title="two" if key == "duplicate" else key)).encode()

        def extract(entry, raw, q):
            return json.loads(raw)

        initial = [doc("web", k) for k in ("one", "two", "three", "failed", "duplicate")]
        initial.extend([doc("filing", "filing1"), doc("patent", "patent1"),
                        dict(doc("paper", "paper1"), authorLookup=True)])
        expanded = [doc("patent", "patent2"), doc("filing", "filing2"), doc("web", "four")]
        searches = [search(k) for k in ("cr", "cninfo", "gp", "author")]
        extra = [search(k) for k in ("authorOA", "cninfo")]
        events = []
        with tempfile.TemporaryDirectory() as folder, patch.object(rs, "_get", fake_get), \
                patch.object(rs, "_searches", return_value=searches), patch.object(rs, "_extract_links", return_value=[]), \
                patch.object(rs, "_expand", return_value=(extra, expanded)), \
                patch.object(rs, "_candidates", side_effect=[initial, []]), \
                patch.multiple(rs, _filing=extract, _patent=extract, _web_content=extract, _paper=extract):
            data = rs.collect(dict(field="乙醇脱水渗透汽化"), [], folder, events.append)
            self.assertEqual(events, json.loads((Path(folder) / "research.json").read_text("utf8"))["events"])
        expected = []
        for low, high, n in [(0, 15, 4), (15, 52, 8), (52, 65, 2), (65, 85, 3)]:
            expected.extend(low + (high - low) * k // n for k in range(n + 1))
        self.assertEqual([event["pct"] for event in events], expected + [85])
        self.assertEqual(len(data["items"]), 9)
        self.assertEqual(len(data["errors"]), 1)
        self.assertEqual(len(data["searches"]), 6)
        self.assertEqual(events[0]["bygroup"], {k: dict(done=0, total=1) for k in ("tech", "company", "patent", "market")})
        self.assertEqual(events[-1]["bygroup"], {k: dict(done=n, total=n) for k, n in
                                                 dict(tech=7, company=3, patent=3, market=4).items()})
        self.assertEqual(events[-1]["counts"], dict(web=4, patent=2, filing=2, paper=1, registry=0, grant=0, open=0))
        for event in events:
            captured = event["captured"]
            self.assertEqual(captured, sum(event["counts"].values()))
            recent = data["items"][max(0, captured - 6):captured]
            self.assertEqual(event["recent"], [{key: item[key] for key in ("at", "kind", "source", "title", "sha256")}
                                                for item in reversed(recent)])
            for row in event["bygroup"].values():
                self.assertLessEqual(row["done"], row["total"])

    def test_scan_offline_expired_and_empty_are_zero(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(rs, "_get") as transport:
            for project, kwargs in (({}, {}), ({"field": "双极膜"}, {"deadline": time.monotonic()-1}),
                                     ({"field": "双极膜"}, {"online": False})):
                event = rs.collect(project, [], folder, **kwargs)["events"][-1]
                self.assertEqual((event["pct"], event["captured"], event["recent"]), (0, 0, []))
                self.assertTrue(all(row == dict(done=0, total=0) for row in event["bygroup"].values()))
            transport.assert_not_called()
