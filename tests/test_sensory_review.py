from domain import programming, sensory_review
from domain.seed import AS_OF
from runtime.errors import BusinessError

from tests.support import CinemaCase


class SensoryTest(CinemaCase):
    def test_observation_cannot_follow_the_screening(self):
        with self.assertRaisesRegex(BusinessError,"precede"):
            self.check(observed=18200)

    def test_expired_rehearsal_is_held(self):
        config=programming.revision(self.db,"FOG-18",1)
        self.assertIn("rehearsal_expired",sensory_review.issues(self.db,config,{"observed":1,"maximum_db":40,
                                    "flashing_seen":0,"aisle_lux":20,"setup_ref":"PROBE-FOG-18"},AS_OF))

    def test_regular_configuration_does_not_excuse_new_flashing(self):
        bad=self.check(flashing_seen=True)
        result=sensory_review.describe(self.db,{"showing":"FOG-18","version":1,"as_of":AS_OF})
        self.assertEqual(result["observed"]["code"],bad["code"])
        self.assertIn("unplanned_flashing",result["problems"])

    def test_waiting_draft_requires_its_own_evidence(self):
        self.stage()
        self.invalid("missing_rehearsal",programming.publish,{"showing":"FOG-18","version":2,"as_of":AS_OF})

    def test_dark_aisle_and_excess_volume_emit_separate_reasons(self):
        self.check(maximum_db=85,aisle_lux=3)
        report=sensory_review.monitor(self.db,{"as_of":AS_OF})
        self.assertEqual(report["rehearsals_to_repeat"][0]["problems"],
                         ["volume_over_promised_cap","gentle_aisle_too_dark"])

    def test_measured_light_recovery_is_reported(self):
        self.check(code="CHECK-NO",setup_ref="P-NO",maximum_db=90,aisle_lux=3)
        self.check(code="CHECK-YES",setup_ref="P-YES",observed=17430)
        comparison=sensory_review.compare_rehearsals(self.db,{"earlier":"CHECK-NO","later":"CHECK-YES"})
        self.assertEqual(comparison["volume_delta_db"],-46)
        self.assertIn("gentle_aisle_too_dark",comparison["resolved"])
