"""Provide a real projection program and opt-in audience on a fresh SQLite store."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from domain import curation, programming, sensory_review, shortlist_release
from domain.seed import AS_OF, AUDIENCE, seed
from runtime.errors import BusinessError
from runtime.storage import connect


class CinemaCase(TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"rooms.sqlite"
        self.db=connect(self.path)
        self.addCleanup(self.db.close)
        seed(self.db)
        self.db.commit()

    def invalid(self,pattern,handler,data):
        with self.assertRaisesRegex(BusinessError,pattern):
            handler(self.db,data)

    def stage(self,**changes):
        return programming.stage(self.db,{"showing":"FOG-18","previous_version":1,"venue":"HALL-A",
              "permit":"RIGHT-FOG-FILM","starts":18100,"ends":19100,"volume_cap":55,
              "moving_light":False,"intermission":False,"arrangement":"gentle",**changes})

    def check(self,**changes):
        return sensory_review.record(self.db,{"code":"NEW-CHECK","showing":"FOG-18","version":1,"observed":17400,
                    "maximum_db":44,"aisle_lux":19,"captions_verified":True,"flashing_seen":False,
                    "setup_ref":"SESSION-PROBE",**changes})

    def shortlist(self,label="WAIT-FIRST",limit=3):
        return curation.create(self.db,{"draft":label,"audience":AUDIENCE,"as_of":AS_OF,"max_items":limit})

    def issue(self,label="WAIT-FIRST",name="PRINT-FIRST",ref="STAMP-FIRST"):
        return shortlist_release.issue(self.db,{"draft":label,"issue":name,"proof":ref,"as_of":AS_OF})

    def profile(self,**changes):
        return {"audience":AUDIENCE,"version":1,"consent":True,"ceiling_db":55,"aisle_minimum":12,
                "no_flash":True,"step_free":True,"captions":True,
                "windows":[{"opens":16000,"closes":25000}],
                "themes":[{"theme":"nature","preference":5},{"theme":"letters","preference":4}],**changes}
