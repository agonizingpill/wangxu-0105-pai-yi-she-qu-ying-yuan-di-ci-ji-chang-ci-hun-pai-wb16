from domain import audience, programming, shortlist_release
from domain.seed import AS_OF, AUDIENCE

from tests.support import CinemaCase


class ReleaseTest(CinemaCase):
    def test_exact_revision_and_rehearsal_are_frozen(self):
        self.shortlist()
        proof=self.issue()["choices"]
        self.assertTrue(all(row["version"]==1 and row["sensory_ref"].startswith("CHECK-") for row in proof))

    def test_new_rehearsal_invalidates_prepared_sheet(self):
        self.shortlist()
        self.check()
        with self.assertRaisesRegex(Exception,"refresh the shortlist"):
            self.issue()

    def test_revoked_film_is_suppressed_from_live_print_read(self):
        self.shortlist()
        self.issue()
        programming.retract_right(self.db,{"permit":"RIGHT-FOG-FILM","version":1,"reason":"授权撤回"})
        show=shortlist_release.visible(self.db,{"issue":"PRINT-FIRST","as_of":AS_OF})
        self.assertNotIn("FOG-18",{item["showing"] for item in show["choices"]})
        self.assertEqual(show["suppressed"][0]["reason"],"permission_or_rehearsal_invalid")

    def test_opt_out_blocks_prior_read_as_well(self):
        self.shortlist()
        self.issue()
        audience.revoke(self.db,{"audience":AUDIENCE})
        self.invalid("did not opt in",shortlist_release.visible,{"issue":"PRINT-FIRST","as_of":AS_OF})

    def test_retraction_is_a_once_signed_physical_action(self):
        self.shortlist()
        self.issue()
        request={"issue":"PRINT-FIRST","as_of":AS_OF+1,"reason":"收回现场领单","reference":"RETURN-01"}
        shortlist_release.retract(self.db,request)
        self.invalid("retracts once",shortlist_release.retract,request)
        self.assertEqual(shortlist_release.circulation_report(self.db,{"as_of":AS_OF+2})["issue_counts"]["retracted"],1)

    def test_empty_hold_shortlist_cannot_be_issued(self):
        audience.update(self.db,self.profile(ceiling_db=25))
        self.shortlist()
        with self.assertRaisesRegex(Exception,"No independently"):
            self.issue()
