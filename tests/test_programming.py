from domain import programming
from domain.seed import AS_OF
from runtime.errors import BusinessError

from tests.support import CinemaCase


class ProgrammingTest(CinemaCase):
    def test_staged_change_does_not_leak_into_active_calendar(self):
        self.stage()
        current=programming.public_calendar(self.db,{"as_of":AS_OF})
        self.assertEqual(current["published"][0]["version"],1)

    def test_stale_stage_counter_is_refused(self):
        self.stage()
        with self.assertRaisesRegex(BusinessError,"draft version changed"):
            self.stage()

    def test_right_cannot_cover_foreign_title_or_room(self):
        with self.assertRaisesRegex(BusinessError,"current projection permission"):
            self.stage(venue="HALL-B")

    def test_permission_window_contains_whole_screening(self):
        with self.assertRaisesRegex(BusinessError,"permission window"):
            self.stage(starts=29500,ends=30400)

    def test_revoked_right_removes_actual_active_version(self):
        programming.retract_right(self.db,{"permit":"RIGHT-FOG-FILM","version":1,"reason":"授权回收"})
        shows=programming.public_calendar(self.db,{"as_of":AS_OF})["published"]
        self.assertNotIn("FOG-18",{row["showing"] for row in shows})

    def test_overlap_slot_prevents_publication(self):
        self.stage(starts=19000,ends=19800)
        self.check(version=2)
        self.invalid("overlapping",programming.publish,{"showing":"FOG-18","version":2,"as_of":AS_OF})

    def test_release_after_correct_recheck_moves_active_revision(self):
        self.stage()
        self.check(version=2)
        published=programming.publish(self.db,{"showing":"FOG-18","version":2,"as_of":AS_OF})
        self.assertEqual(published["active"],2)
