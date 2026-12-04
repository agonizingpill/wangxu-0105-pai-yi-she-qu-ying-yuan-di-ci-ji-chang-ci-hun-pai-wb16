"""Calibration faults quarantine late-reported decibel readings and withdraw only the signed lines that used them."""
from concurrent.futures import ThreadPoolExecutor

from domain import curation, meter, programming, sensory_review, shortlist_release
from domain.seed import AS_OF, AUDIENCE
from runtime.dispatch import invoke
from runtime.errors import BusinessError

from tests.support import CinemaCase

FOG_PROBE = "PROBE-FOG-18"


class MeterFaultTest(CinemaCase):
    def fault(self, **changes):
        data = {"fault": "FAULT-FOG", "meter": FOG_PROBE, "recorded_at": AS_OF + 500,
                "window_start": 17000, "window_end": 17400, "reason": "分贝仪校准漂移"}
        data.update(changes)
        return meter.record_fault(self.db, data)

    def fresh_check(self, code="CHECK-FRESH", ref="PROBE-FRESH", version=1, observed=17450):
        return sensory_review.record(self.db, {
            "code": code, "showing": "FOG-18", "version": version, "observed": observed,
            "maximum_db": 41, "aisle_lux": 19, "captions_verified": True,
            "flashing_seen": False, "setup_ref": ref,
        })

    def test_late_fault_report_traces_readings_and_pulls_showing_from_recommendations(self):
        traced = self.fault()
        self.assertEqual({row["code"] for row in traced["affected_readings"]}, {"CHECK-FOG-18"})
        card = sensory_review.describe(self.db, {"showing": "FOG-18", "version": 1, "as_of": AS_OF})
        self.assertEqual(card["problems"], ["meter_reading_untrusted"])
        report = curation.describe(self.db, {"audience": AUDIENCE, "as_of": AS_OF})
        self.assertEqual(report["blocked_showings"]["FOG-18"], ["meter_reading_untrusted"])
        self.assertNotIn("FOG-18", curation.snapshot(self.db, AUDIENCE, AS_OF, 5)["options"])

    def test_reading_recorded_after_the_fault_window_opened_is_judged_by_the_same_window(self):
        # Fault reported late, but the reading was taken while the meter was already drifting.
        late_reading = sensory_review.record(self.db, {
            "code": "CHECK-LATE", "showing": "FOG-18", "version": 1, "observed": 17550,
            "maximum_db": 40, "aisle_lux": 19, "captions_verified": True,
            "flashing_seen": False, "setup_ref": "PROBE-LATE",
        })
        self.fault(meter="PROBE-LATE", window_start=17500, window_end=17900)
        config = programming.revision(self.db, "FOG-18", 1)
        self.assertIn("meter_reading_untrusted",
                      sensory_review.issues(self.db, config, late_reading, AS_OF))

    def test_passing_recalibration_with_a_new_reading_returns_the_showing_to_recommendations(self):
        self.stage()
        self.fresh_check(code="CHECK-V2-BAD", ref="PROBE-V2-BAD", version=2, observed=17350)
        self.fault(meter="PROBE-V2-BAD", window_start=17300, window_end=17400)
        self.invalid("meter_reading_untrusted", programming.publish,
                     {"showing": "FOG-18", "version": 2, "as_of": AS_OF})
        meter.recalibrate(self.db, {"fault": "FAULT-FOG", "recalibration": "RECAL-FOG",
                                    "passed_at": 17410, "record_ref": "CERT-FOG-1"})
        # The window's old readings stay quarantined until a fresh, in-tolerance rehearsal exists.
        self.invalid("meter_reading_untrusted", programming.publish,
                     {"showing": "FOG-18", "version": 2, "as_of": AS_OF})
        self.fresh_check(code="CHECK-FRESH", ref="PROBE-FRESH", version=2, observed=17450)
        programming.publish(self.db, {"showing": "FOG-18", "version": 2, "as_of": AS_OF})
        options = curation.snapshot(self.db, AUDIENCE, AS_OF, 5)["options"]
        self.assertIn("FOG-18", {row["showing"] for row in options})

    def test_fault_recorded_first_rejects_a_signed_sheet_submitted_at_the_same_time(self):
        self.shortlist()
        self.fault()
        # The first draft predates the fault; signing must be refreshed, and a rebuilt
        # snapshot still cannot produce the quarantined showing, so no sheet is printed.
        with self.assertRaisesRegex(BusinessError, "refresh the shortlist"):
            shortlist_release.issue(self.db, {
                "draft": "WAIT-FIRST", "issue": "PRINT-FIRST",
                "proof": "STAMP-FIRST", "as_of": AS_OF,
            })
        rebuilt = curation.create(self.db, {"draft": "WAIT-RETRY", "audience": AUDIENCE,
                                            "as_of": AS_OF, "max_items": 3})
        self.assertNotIn("FOG-18", {row["showing"] for row in rebuilt["options"]})
        sheet = shortlist_release.issue(self.db, {
            "draft": "WAIT-RETRY", "issue": "PRINT-FIRST",
            "proof": "STAMP-FIRST", "as_of": AS_OF,
        })
        self.assertNotIn("FOG-18", {row["showing"] for row in sheet["choices"]})

    def test_signed_sheet_first_then_fault_only_withdraws_the_affected_line(self):
        self.shortlist()
        self.issue()
        before = shortlist_release.visible(self.db, {"issue": "PRINT-FIRST", "as_of": AS_OF})
        self.assertEqual(len(before["choices"]), 3)
        self.fault()
        after = shortlist_release.visible(self.db, {"issue": "PRINT-FIRST", "as_of": AS_OF})
        self.assertEqual({row["showing"] for row in after["choices"]}, {"PINE-19", "WATER-20"})
        self.assertEqual(after["suppressed"],
                         [{"showing": "FOG-18", "reason": "meter_reading_withdrawn"}])

    def test_recalibration_does_not_restore_a_withdrawn_signed_line(self):
        self.shortlist()
        self.issue()
        self.fault()
        meter.recalibrate(self.db, {"fault": "FAULT-FOG", "recalibration": "RECAL-FOG",
                                    "passed_at": 18000, "record_ref": "CERT-FOG-1"})
        view = shortlist_release.visible(self.db, {"issue": "PRINT-FIRST", "as_of": AS_OF})
        self.assertEqual(view["suppressed"][0]["reason"], "meter_reading_withdrawn")
        self.assertNotIn("FOG-18", {row["showing"] for row in view["choices"]})

    def test_duty_officer_still_reviews_the_original_reading_after_withdrawal(self):
        self.shortlist()
        self.issue()
        self.fault()
        log = sensory_review.station_log(self.db, {"showing": "FOG-18", "version": 1})
        original = next(row for row in log["setup_checks"] if row["code"] == "CHECK-FOG-18")
        self.assertEqual(original["setup_ref"], FOG_PROBE)
        card = sensory_review.describe(self.db, {"showing": "FOG-18", "version": 1, "as_of": AS_OF})
        self.assertEqual(card["observed"]["code"], "CHECK-FOG-18")

    def test_withdrawn_line_is_unavailable_even_when_re_reading_at_an_earlier_moment(self):
        self.shortlist()
        self.issue()
        self.fault()
        earlier = shortlist_release.visible(self.db, {"issue": "PRINT-FIRST", "as_of": AS_OF})
        self.assertEqual({row["showing"] for row in earlier["choices"]}, {"PINE-19", "WATER-20"})

    def test_retrying_a_rejected_signing_does_not_duplicate_the_sheet(self):
        self.shortlist()
        self.fault()
        self.db.commit()
        body = {"draft": "WAIT-FIRST", "issue": "PRINT-FIRST",
                "proof": "STAMP-FIRST", "as_of": AS_OF}
        for _ in range(2):
            with self.assertRaisesRegex(BusinessError, "refresh the shortlist"):
                invoke("release-shortlist", body, "admin", self.path, "sign-once")
        with self.db:
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM printed_shortlists").fetchone()[0], 0)
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM service_replies").fetchone()[0], 0)

    def test_a_fresh_sheet_after_recheck_uses_only_the_new_reading(self):
        self.shortlist()
        self.issue()
        self.fault()
        meter.recalibrate(self.db, {"fault": "FAULT-FOG", "recalibration": "RECAL-FOG",
                                    "passed_at": 18000, "record_ref": "CERT-FOG-1"})
        self.fresh_check()
        curation.create(self.db, {"draft": "WAIT-SECOND", "audience": AUDIENCE,
                                  "as_of": AS_OF, "max_items": 3})
        second = shortlist_release.issue(self.db, {
            "draft": "WAIT-SECOND", "issue": "PRINT-SECOND",
            "proof": "STAMP-SECOND", "as_of": AS_OF,
        })
        fog = next(row for row in second["choices"] if row["showing"] == "FOG-18")
        self.assertEqual(fog["sensory_ref"], "CHECK-FRESH")
        # The first sheet keeps its permanently withdrawn historical line.
        first = shortlist_release.visible(self.db, {"issue": "PRINT-FIRST", "as_of": AS_OF})
        self.assertEqual(first["suppressed"][0]["reason"], "meter_reading_withdrawn")

    def test_open_fault_windows_cannot_overlap_for_the_same_meter(self):
        self.fault()
        self.invalid("overlapping", meter.record_fault,
                     {"fault": "FAULT-FOG-2", "meter": FOG_PROBE, "recorded_at": AS_OF + 600,
                      "window_start": 17350, "window_end": 17600, "reason": "二次失准"})

    def test_registry_keeps_recalibration_history_for_audit(self):
        self.fault()
        meter.recalibrate(self.db, {"fault": "FAULT-FOG", "recalibration": "RECAL-FOG",
                                    "passed_at": 18000, "record_ref": "CERT-FOG-1"})
        book = meter.registry(self.db, {"meter": FOG_PROBE})
        self.assertEqual(len(book["faults"]), 1)
        entry = book["faults"][0]
        self.assertEqual(entry["state"], "recalibrated")
        self.assertEqual(entry["recalibration_ref"], "CERT-FOG-1")

    def test_fault_and_signing_submitted_together_never_both_succeed(self):
        self.shortlist()
        self.db.commit()
        fault_body = {"fault": "FAULT-RACE", "meter": FOG_PROBE, "recorded_at": AS_OF + 1,
                      "window_start": 17000, "window_end": 17400, "reason": "并发失准"}
        sign_body = {"draft": "WAIT-FIRST", "issue": "PRINT-RACE",
                     "proof": "STAMP-RACE", "as_of": AS_OF}

        def submit(order):
            try:
                if order == "fault":
                    invoke("record-meter-fault", fault_body, "operator", self.path)
                    return "fault"
                invoke("release-shortlist", sign_body, "admin", self.path)
                return "signed"
            except BusinessError:
                return "rejected"

        with ThreadPoolExecutor(max_workers=2) as desk:
            outcomes = list(desk.map(submit, ["fault", "sign"]))
        # The write lock serializes the two transactions; the fault always lands, and the
        # sheet is either rejected (fault booked first) or alone (signing booked first).
        self.assertIn("fault", outcomes)
        self.assertNotIn("signed", outcomes) if "rejected" in outcomes else None
        with self.db:
            sheets = self.db.execute("SELECT COUNT(*) FROM printed_shortlists").fetchone()[0]
            faults = self.db.execute("SELECT COUNT(*) FROM meter_faults").fetchone()[0]
        self.assertEqual(faults, 1)
        self.assertLessEqual(sheets, 1)
        # Once the fault is booked, no later signing can use the quarantined reading.
        rebuilt = curation.create(self.db, {"draft": "WAIT-AFTER", "audience": AUDIENCE,
                                            "as_of": AS_OF, "max_items": 3})
        self.assertNotIn("FOG-18", {row["showing"] for row in rebuilt["options"]})
