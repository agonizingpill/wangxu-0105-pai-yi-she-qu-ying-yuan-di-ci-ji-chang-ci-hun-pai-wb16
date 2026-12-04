from concurrent.futures import ThreadPoolExecutor

from domain import programming
from domain.seed import AS_OF, AUDIENCE, demo, seed
from runtime.dispatch import invoke
from runtime.errors import BusinessError
from runtime.storage import connect

from tests.support import CinemaCase


class RolloutTest(CinemaCase):
    def test_seeded_replay_carries_rights_to_live_suggestions(self):
        outcome=demo(self.db)
        self.assertTrue(outcome["draft_stayed_current"])
        self.assertEqual(len(outcome["after_right_revoked"]["choices"]),2)
        self.assertIn("decided",outcome["double_issue_guard"])

    def test_two_desk_leads_cannot_issue_a_single_draft_twice(self):
        invoke("create-shortlist",{"draft":"RACE","audience":AUDIENCE,"as_of":AS_OF,"max_items":3},"operator",self.path)

        def post(identifier):
            data={"draft":"RACE","issue":identifier,"proof":identifier+"-REF","as_of":AS_OF}
            try:
                invoke("release-shortlist",data,"admin",self.path)
            except BusinessError as error:
                return error.code
            return "published"

        with ThreadPoolExecutor(max_workers=2) as clients:
            outcomes=list(clients.map(post,["ISSUE-A","ISSUE-B"]))
        self.assertEqual(outcomes.count("published"),1)
        with connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM printed_shortlists").fetchone()[0],1)

    def test_rights_retraction_survives_restart_and_seed(self):
        revoke={"permit":"RIGHT-FOG-FILM","version":1,"reason":"授权终止"}
        invoke("retract-right",revoke,"admin",self.path)
        with connect(self.path) as instance:
            seed(instance)
            self.assertEqual(programming.right(instance,"RIGHT-FOG-FILM")["state"],"revoked")

    def test_viewer_cannot_change_projection_state(self):
        with self.assertRaisesRegex(BusinessError,"Role"):
            invoke("publish-showing",{"showing":"FOG-18","version":1,"as_of":AS_OF},"viewer",self.path)

    def test_dynamic_report_does_not_reuse_a_revoked_snapshot(self):
        request={"as_of":AS_OF}
        initial=invoke("public-calendar",request,"viewer",self.path,"calendar-read")
        invoke("retract-right",{"permit":"RIGHT-FOG-FILM","version":1,"reason":"授权收回"},"admin",self.path)
        later=invoke("public-calendar",request,"viewer",self.path,"calendar-read")
        self.assertGreater(len(initial["published"]),len(later["published"]))
