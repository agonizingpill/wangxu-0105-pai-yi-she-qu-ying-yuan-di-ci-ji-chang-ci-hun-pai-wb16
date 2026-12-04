from domain import audience
from domain.seed import AUDIENCE

from tests.support import CinemaCase


class AudienceTest(CinemaCase):
    def test_profile_revision_prevents_stale_opt_in(self):
        self.invalid("revision changed",audience.update,self.profile(version=0))

    def test_time_windows_must_be_disjoint(self):
        profile=self.profile(windows=[{"opens":15500,"closes":19000},{"opens":17000,"closes":21000}])
        self.invalid("disjoint",audience.update,profile)

    def test_repeated_theme_is_not_a_weighting_backdoor(self):
        profile=self.profile(themes=[{"theme":"nature","preference":3},{"theme":"nature","preference":5}])
        self.invalid("only once",audience.update,profile)

    def test_opt_out_discards_pending_drafts(self):
        self.shortlist()
        self.assertFalse(audience.revoke(self.db,{"audience":AUDIENCE})["consent"])
        self.assertEqual(self.db.execute("SELECT disposition FROM shortlist_drafts").fetchone()[0],"discarded")

    def test_feedback_cites_issued_showing_instead_of_free_text(self):
        form={"audience":AUDIENCE,"shortlist":"UNMADE","showing":"FOG-18","receipt":"WRONG","chosen":True}
        self.invalid("actual unretracted",audience.record_choice,form)

    def test_feedback_updates_actual_theme_counts(self):
        self.shortlist()
        self.issue()
        before=audience.watch_history(self.db,AUDIENCE)["nature"]
        data={"audience":AUDIENCE,"shortlist":"PRINT-FIRST","showing":"FOG-18","receipt":"YES-FEEDBACK","chosen":True}
        self.assertEqual(audience.record_choice(self.db,data)["theme"],"nature")
        self.assertEqual(audience.watch_history(self.db,AUDIENCE)["nature"],(before[0]+1,before[1]+1))
