"""Only in-memory synthetic sessions. Run from portal using python -m unittest test_milestones."""
import sqlite3
import unittest
from test_projects import synthetic_form
import projects
import milestones as m


class ServicePlan(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:",isolation_level=None)
        self.addCleanup(self.db.close)
        self.db.row_factory=sqlite3.Row
        self.db.execute("pragma foreign_keys=on")
        projects.init(self.db)
        m.init(self.db)
        m.init(self.db)
        self.db.execute("create table auth_users (id text, role text, name text, enabled integer)")
        self.db.execute("insert into auth_users values ('e','expert','评审乙',1)")
        self.owner=dict(id="a",name="申请甲",role="applicant")
        self.other=dict(id="b",name="申请丙",role="applicant")
        self.staff=dict(id="s",name="中心甲",role="staff")
        self.expert=dict(id="e",name="评审乙",role="expert")
        doc=dict(title="示例项目",summary="包装验证",team=[dict(name="甲",role="试制")])
        doc=synthetic_form(**doc)
        draft=self.project("create",self.owner,**doc)
        self.draft=self.project("create",self.owner,**doc)
        self.x=self.project("submit",self.owner,draft)
        self.pid=self.x["id"]
        self.row=self.project("get",self.staff,self.x)
        self.nodes=[dict(title="注册公司",key="registration",owner="经办甲",done=True),
                    dict(title="小试",key="sample",due="2023-05-01",note="核对样品"),
                    dict(title="Demo 验证",key="demo")]

    def project(self,op,user,item=None,**data):
        if item:
            data.update(id=item["id"],version=item["version"])
        self.db.execute("BEGIN IMMEDIATE")
        code,out=projects.handle(self.db,projects.BASE+op,data,user)
        self.db.commit()
        self.assertEqual(code,200,out)
        return out["project"]

    def call(self,user,nodes=None,pid=None,version=None):
        data={"id":pid or self.pid}
        if nodes is not None:
            data.update(nodes=nodes,version=self.row["version"] if version is None else version)
        self.db.execute("BEGIN IMMEDIATE")
        try:
            res=m.handle(self.db,data,user)
            self.db.commit()
            return res
        except Exception:
            self.db.rollback()
            raise

    def test_owner_isolation_expert_revocation_and_scope(self):
        self.assertEqual(self.call(self.owner)["nodes"],[])
        for user in (self.other,self.expert,None):
            with self.assertRaises(PermissionError):
                self.call(user)
        with self.assertRaises(PermissionError):
            self.call(self.owner,self.nodes)
        with self.assertRaises(PermissionError):
            self.call(self.staff,pid=self.draft["id"])
        result=self.call(self.staff,self.nodes)
        self.assertFalse(self.call(self.owner)["editable"])
        self.assertEqual(self.call(self.owner)["nodes"],result["nodes"])
        row=self.project("update",self.staff,dict(result,id=self.pid),expertId="e")
        self.assertEqual(self.call(self.expert)["nodes"],result["nodes"])
        with self.assertRaises(PermissionError):
            self.call(self.expert,[])
        self.project("update",self.staff,row,expertId="")
        with self.assertRaises(PermissionError):
            self.call(self.expert)
        self.assertEqual(self.call(self.owner,pid=self.draft["id"])["nodes"],[])

    def test_reorder_rename_finish_reopen_delete_and_stale_write(self):
        now=self.call(self.staff,self.nodes)
        self.assertEqual(now["summary"],m.summary(self.db,self.pid))
        self.assertEqual(now["summary"]["next"],"小试")
        self.assertTrue(now["summary"]["late"])
        with self.assertRaises(ValueError):
            self.call(self.staff,[])
        same=self.call(self.staff,now["nodes"],version=now["version"])
        self.assertEqual(now["version"],same["version"])
        self.assertIsNone(same["event"])
        a,b,c=now["nodes"]
        self.assertTrue(a["doneAt"])
        self.assertFalse(b["doneAt"])
        edit=[a,dict(c,title="自定义赛事",key="",owner="团队"),dict(b,done=True)]
        nxt=self.call(self.staff,edit,version=now["version"])
        self.assertEqual(nxt["summary"]["done"],2)
        self.assertFalse(nxt["summary"]["late"])
        self.assertIn("已调整顺序",nxt["event"]["text"])
        self.assertEqual(nxt["summary"]["next"],"自定义赛事")
        self.assertEqual(nxt["nodes"][0]["doneAt"],a["doneAt"])
        self.assertEqual(self.call(self.owner)["summary"],nxt["summary"])
        edit=[dict(a,done=False),nxt["nodes"][-1]]
        final=self.call(self.staff,edit,version=nxt["version"])
        self.assertIn("重开",final["event"]["text"])
        self.assertEqual(final["nodes"][0]["doneAt"],"")
        self.assertEqual(final["summary"]["total"],2)
        view=self.project("get",self.owner,self.x)
        self.assertEqual((view["stage"],view["tech"],view["market"],view["next"]),(1,"pending","pending",""))
        self.assertEqual(sum(z["kind"]=="nodes" for z in view["events"]),3)
        empty=self.call(self.staff,[],version=final["version"])
        self.assertEqual(empty["summary"]["total"],0)
        self.assertEqual(self.db.execute("select count(*) from project_milestones").fetchone()[0],4)

    def test_input_checks_and_cross_project_ids(self):
        for bad in ([dict(title=" ")],[dict(title=3)],[dict(title="x",done=1)],
                    [dict(title="x",owner="\x01")],[dict(title="x",key="forged")],
                    [dict(title="x",due="2026-02-29")],[dict(title="x",stage=4)],
                    [dict(title="x",id="foreign")],[dict(title="x")]*33):
            with self.assertRaises(ValueError):
                self.call(self.staff,bad)
        now=self.call(self.staff,self.nodes)
        with self.assertRaises(ValueError):
            self.call(self.staff,now["nodes"]*2,version=now["version"])
        submitted=self.project("submit",self.owner,self.draft)
        second=self.project("get",self.staff,submitted)
        with self.assertRaises(ValueError):
            self.call(self.staff,now["nodes"],pid=second["id"],version=second["version"])
        self.assertEqual(self.call(self.owner,pid=second["id"])["nodes"],[])

    def test_closed_and_cascade(self):
        first=self.call(self.staff,self.nodes)
        self.project("stop",self.staff,dict(first,id=self.pid),text="结束")
        result=self.call(self.staff)
        self.assertEqual(result["summary"]["next"],"")
        self.assertFalse(result["summary"]["late"])
        self.assertFalse(result["editable"])
        with self.assertRaises(PermissionError):
            self.call(self.staff,[],version=result["version"])
        for table in ("project_events","project_revisions"):
            self.db.execute("delete from "+table+" where projectId=?",(self.pid,))
        self.db.execute("delete from projects where id=?",(self.pid,))
        self.assertEqual(self.db.execute("select count(*) from project_milestones").fetchone()[0],0)


if __name__=="__main__":
    unittest.main()
