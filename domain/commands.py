"""Expose independent programming, observed constraints and printed suggestion actions."""
from domain import audience, curation, meter, programming, sensory_review, shortlist_release

ANY=("admin","operator","viewer")
STAFF=("admin","operator")
ADMIN=("admin",)


def wrap(handler,roles):
    def invoke(conn,data,_role):
        return handler(conn,data)
    return invoke,roles


OPERATIONS={
    "public-calendar":wrap(programming.public_calendar,ANY),"issue-right":wrap(programming.issue_right,ADMIN),
    "retract-right":wrap(programming.retract_right,ADMIN),"open-showing":wrap(programming.create_showing,ADMIN),
    "stage-showing":wrap(programming.stage,STAFF),"publish-showing":wrap(programming.publish,ADMIN),
    "withdraw-showing":wrap(programming.withdraw,ADMIN),"record-rehearsal":wrap(sensory_review.record,STAFF),
    "rehearsal-card":wrap(sensory_review.describe,STAFF),"rehearsal-log":wrap(sensory_review.station_log,STAFF),
    "compare-rehearsals":wrap(sensory_review.compare_rehearsals,STAFF),"repeat-monitor":wrap(sensory_review.monitor,STAFF),
    "update-audience":wrap(audience.update,STAFF),"revoke-audience":wrap(audience.revoke,STAFF),
    "audience-summary":wrap(audience.summarize,STAFF),"record-choice":wrap(audience.record_choice,STAFF),
    "create-shortlist":wrap(curation.create,STAFF),"compare-shortlist":wrap(curation.filter_comparison,STAFF),
    "curation-summary":wrap(curation.describe,STAFF),"showing-explanation":wrap(curation.comparison_card,STAFF),
    "release-shortlist":wrap(shortlist_release.issue,ADMIN),"retract-shortlist":wrap(shortlist_release.retract,ADMIN),
    "public-shortlist":wrap(shortlist_release.visible,ANY),"discard-shortlist":wrap(shortlist_release.discard,STAFF),
    "rehearsal-queue":wrap(sensory_review.rehearsal_queue,STAFF),"programming-mix":wrap(curation.programming_mix,STAFF),
    "record-meter-fault":wrap(meter.record_fault,STAFF),"recalibrate-meter":wrap(meter.recalibrate,STAFF),
    "meter-fault-registry":wrap(meter.registry,STAFF),
    "recent-shortlist":wrap(shortlist_release.most_recent_sheet,STAFF),"issued-sheets":wrap(shortlist_release.history,STAFF),"circulation-report":wrap(shortlist_release.circulation_report,STAFF),
}
NO_REPLAY=frozenset(name for name in OPERATIONS if name in {
    "public-calendar","rehearsal-card","rehearsal-log","repeat-monitor","audience-summary",
    "rehearsal-queue","programming-mix","recent-shortlist","compare-shortlist","curation-summary","showing-explanation","public-shortlist","issued-sheets","circulation-report","meter-fault-registry",
})
