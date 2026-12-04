from domain import audience, curation, programming, sensory_review, shortlist_release
from domain.seed import AS_OF, AUDIENCE
from runtime.dispatch import invoke

from tests.support import CinemaCase


class RecoveryTest(CinemaCase):
    def test_draft_rehearsal_appears_in_staff_queue_without_becoming_public(self):
        staged=self.stage()
        duties=sensory_review.rehearsal_queue(self.db,{"as_of":AS_OF,"venue":"HALL-A"})
        self.assertEqual(duties["needs_rehearsal"],[{
            "showing":"FOG-18","version":staged["version"],"duty":"draft","starts":18100,
            "problems":["missing_rehearsal"],
        }])
        calendar=programming.public_calendar(self.db,{"as_of":AS_OF})
        self.assertEqual(next(x["starts"] for x in calendar["published"] if x["showing"]=="FOG-18"),18000)

    def test_computed_programming_mix_measures_varied_themes_and_gap(self):
        options=curation.programming_mix(self.db,{"audience":AUDIENCE,"as_of":AS_OF,"max_items":3})
        self.assertEqual(options["theme_mix"],["letters","nature"])
        self.assertGreater(options["span_seconds"],3000)
        self.assertGreaterEqual(options["minimum_gap"],100)

    def test_recheck_republication_invalidates_print_but_does_not_change_snapshot(self):
        self.shortlist()
        issued=self.issue()
        self.stage()
        self.check(version=2)
        programming.publish(self.db,{"showing":"FOG-18","version":2,"as_of":AS_OF})
        seen=shortlist_release.visible(self.db,{"issue":"PRINT-FIRST","as_of":AS_OF})
        self.assertIn({"showing":"FOG-18","reason":"revision_changed"},seen["suppressed"])
        frozen=next(choice for choice in issued["choices"] if choice["showing"]=="FOG-18")
        self.assertEqual(frozen["version"],1)

    def test_historical_feedback_update_forces_a_different_draft_digest(self):
        self.shortlist()
        self.issue()
        prepared=self.shortlist("NEXT")
        audience.record_choice(self.db,{"audience":AUDIENCE,"shortlist":"PRINT-FIRST","showing":"FOG-18",
                                       "receipt":"AFTER-READ","chosen":True})
        latest=curation.filter_comparison(self.db,{"draft":prepared["draft"],"as_of":AS_OF})
        self.assertTrue(latest["stale"])

    def test_most_recent_unretracted_sheet_is_recovered(self):
        self.shortlist()
        first=self.issue()
        self.shortlist("NEXT")
        shortlist_release.issue(self.db,{"draft":"NEXT","issue":"PRINT-NEXT","as_of":AS_OF+2,"proof":"SECOND-REF"})
        shortlist_release.retract(self.db,{"issue":"PRINT-NEXT","as_of":AS_OF+3,
                                          "reason":"现场收回下一份","reference":"READ-BACK"})
        result=shortlist_release.most_recent_sheet(self.db,{"audience":AUDIENCE,"as_of":AS_OF+4})
        self.assertEqual(result["issue"],first["issue"]["code"])

    def test_circulation_counts_privacy_hold_without_exposing_drafts(self):
        invoke("create-shortlist",{"draft":"CUT","audience":AUDIENCE,"as_of":AS_OF,"max_items":3},"operator",self.path)
        invoke("release-shortlist",{"draft":"CUT","issue":"WALL","as_of":AS_OF,"proof":"PR-WALL"},"admin",self.path)
        invoke("revoke-audience",{"audience":AUDIENCE},"operator",self.path)
        changed=invoke("circulation-report",{"as_of":AS_OF},"operator",self.path)
        self.assertEqual(changed["issue_counts"]["privacy_revoked"],1)

    def test_repairing_a_bad_read_changes_only_its_staged_revision(self):
        self.stage()
        self.check(version=2,maximum_db=90)
        problems=sensory_review.rehearsal_queue(self.db,{"as_of":AS_OF,"venue":"HALL-A"})["needs_rehearsal"]
        self.assertEqual(len(problems),1)
        self.check(version=2,code="REPEAT",setup_ref="REP-001",observed=17420)
        problems=sensory_review.rehearsal_queue(self.db,{"as_of":AS_OF,"venue":"HALL-A"})["needs_rehearsal"]
        self.assertFalse(problems)
        self.assertEqual(programming.show(self.db,"FOG-18")["active"],1)

    def test_retracted_right_stale_writer_cannot_reopen_a_permit(self):
        permit="RIGHT-FOG-FILM"
        programming.retract_right(self.db, {"permit":permit,"version":1,"reason":"出样许可终止"})
        self.invalid("already changed",programming.retract_right,
                     {"permit":permit,"version":1,"reason":"另一笔重复撤回"})
        record=programming.right(self.db,permit)
        self.assertEqual(record["version"],2)
        self.assertEqual(record["state"],"revoked")

    def test_lookup_before_actual_issue_time_is_blocked(self):
        self.shortlist()
        self.issue()
        self.invalid("not yet effective",shortlist_release.visible,
                     {"issue":"PRINT-FIRST","as_of":AS_OF-1})
        archive=shortlist_release.history(self.db,{"audience":AUDIENCE})
        self.assertEqual(archive["issued"][0]["issued_at"],AS_OF)
        self.assertFalse(archive["issued"][0]["retracted"])
