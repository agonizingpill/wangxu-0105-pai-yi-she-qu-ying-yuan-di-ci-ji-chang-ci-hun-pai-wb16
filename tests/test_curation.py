from domain import audience, curation
from domain.seed import AS_OF, AUDIENCE

from tests.support import CinemaCase


class CurationTest(CinemaCase):
    def test_gentle_and_step_free_rules_are_distinct(self):
        review=self.shortlist()
        self.assertIn("non_gentle_configuration",review["blocked"]["TOYS-21"])
        self.assertIn("audience_requires_step_free_route",review["blocked"]["STEPS-22"])

    def test_cold_start_and_empirical_theme_preference(self):
        profile=audience.preferences(self.db,AUDIENCE)
        weak=curation.theme_score(profile,"nature",{"nature":(1,10)})
        strong=curation.theme_score(profile,"nature",{"nature":(9,10)})
        self.assertGreater(strong,weak)

    def test_theme_novelty_promotes_nearby_option(self):
        rows=[{"showing":"ONE","score":.9,"starts":1,"title":"A","theme":"garden","venue":"A"},
              {"showing":"TWO","score":.84,"starts":2,"title":"B","theme":"garden","venue":"A"},
              {"showing":"THREE","score":.81,"starts":3,"title":"C","theme":"letters","venue":"B"}]
        self.assertEqual([item["showing"] for item in curation.diversify(rows,3)],["ONE","THREE","TWO"])

    def test_staged_config_does_not_invalidate_current_ranking(self):
        old=self.shortlist()
        self.stage()
        comparison=curation.filter_comparison(self.db,{"draft":old["draft"],"as_of":AS_OF})
        self.assertFalse(comparison["stale"])

    def test_observed_caption_loss_filters_showing(self):
        self.check(captions_verified=False)
        report=curation.comparison_card(self.db,{"audience":AUDIENCE,"showing":"FOG-18","as_of":AS_OF})
        self.assertFalse(report["eligible"])
        self.assertIn("audience_requires_caption_rehearsal",report["reasons"])

    def test_suggestion_changes_after_real_headroom_test(self):
        old=self.shortlist()
        self.check(aisle_lux=7)
        latest=curation.filter_comparison(self.db,{"draft":old["draft"],"as_of":AS_OF})
        self.assertTrue(latest["stale"])
        self.assertIn("FOG-18",latest["removed"])
