"""Issue and recover audience shortlists with current audience permission and playback proof."""
from runtime.errors import BusinessError

from domain import audience, curation, meter, programming, sensory_review
from domain.input import code, integer, require_row, transition, value


def header(conn,key):
    return require_row(conn.execute(
        """
        SELECT s.*,r.reason,r.withdrawn_at FROM printed_shortlists s
        LEFT JOIN shortlist_retractions r ON r.short_code=s.code WHERE s.code=?
        """,(key,),
    ).fetchone(),"Printed shortlist not found")


def rows(conn,key):
    return [dict(row) for row in conn.execute(
        """
        SELECT c.*,v.starts,v.ends,v.venue,a.title,a.theme FROM shortlist_choices c
        JOIN showing_revisions v ON v.showing=c.showing AND v.version=c.version
        JOIN event_showings s ON s.code=c.showing JOIN licensed_films a ON a.code=s.film
        WHERE c.short_code=? ORDER BY c.assigned_rank
        """,(key,),
    )]


def issue(conn,data):
    pending=curation.draft(conn,data)
    if pending["disposition"]!="pending":
        raise BusinessError("Shortlist draft has already been decided")
    moment=integer(data,"as_of")
    if moment<pending["as_of"]:
        raise BusinessError("Publication cannot precede the recommendation snapshot")
    live=curation.snapshot(conn,pending["audience"],moment,pending["max_items"])
    if live["fingerprint"]!=pending["fingerprint"]:
        raise BusinessError("Screening validity or audience preferences changed; refresh the shortlist")
    if not live["options"]:
        raise BusinessError("No independently verified showing fits the audience")
    key=code(data,"issue")
    proof=code(data,"proof")
    conn.execute("INSERT INTO printed_shortlists VALUES(?,?,?,?,?,?)",
                 (key,pending["code"],pending["audience"],moment,live["fingerprint"],proof))
    conn.executemany(
        "INSERT INTO shortlist_choices(short_code,showing,version,sensory_ref,assigned_rank) VALUES(?,?,?,?,?)",
        [(key,item["showing"],item["version"],item["sensory_ref"],item["rank"]) for item in live["options"]],
    )
    conn.execute("UPDATE shortlist_drafts SET disposition='published' WHERE code=?",(pending["code"],))
    transition(conn,key,"shortlist-printed",proof)
    return {"issue":header(conn,key),"choices":rows(conn,key)}


def retract(conn,data):
    current=header(conn,code(data,"issue"))
    moment=integer(data,"as_of")
    if current["withdrawn_at"] is not None or moment<current["issued_at"]:
        raise BusinessError("Published sheet retracts once, after issue")
    ref=code(data,"reference")
    reason=value(data,"reason",minimum=5)
    conn.execute("INSERT INTO shortlist_retractions VALUES(?,?,?,?)",(current["code"],moment,reason,ref))
    transition(conn,current["code"],"shortlist-retracted",ref)
    return header(conn,current["code"])


def inspect_choice(conn,choice,profile,moment):
    recorded=programming.show(conn,choice["showing"])
    frozen=conn.execute(
        "SELECT * FROM sensory_rechecks WHERE code=?", (choice["sensory_ref"],),
    ).fetchone()
    # A signed entry that cited an out-of-calibration reading stays withdrawn forever:
    # a passing recalibration only qualifies new readings, it never restores this line.
    if frozen is not None and meter.reading_issue(conn,dict(frozen)):
        return meter.WITHDRAWN_REASON
    if recorded["active"]!=choice["version"] or recorded["state"]!="open":
        return "revision_changed"
    config=programming.revision(conn,choice["showing"],choice["version"])
    if config["starts"]<moment:
        return "already_started"
    try:
        programming.authorize(conn,config["permit"],recorded,config)
        proof=sensory_review.proof_for(conn,config,moment)
    except BusinessError:
        return "permission_or_rehearsal_invalid"
    if proof["code"]!=choice["sensory_ref"]:
        return "rehearsal_replaced"
    if not audience.time_fit(profile,config) or sensory_review.eligible_for_audience(config,proof,profile):
        return "audience_constraints_changed"
    return None


def visible(conn,data):
    current=header(conn,code(data,"issue"))
    moment=integer(data,"as_of")
    profile=audience.active(conn,current["audience"])
    if current["withdrawn_at"] is not None:
        raise BusinessError("This printed shortlist was retracted")
    if moment<current["issued_at"]:
        raise BusinessError("Shortlist publication is not yet effective")
    permitted=[]
    hold=[]
    for item in rows(conn,current["code"]):
        blocker=inspect_choice(conn,item,profile,moment)
        if blocker:
            hold.append({"showing":item["showing"],"reason":blocker})
        else:
            permitted.append(item)
    return {"issue":current["code"],"choices":permitted,"suppressed":hold,"status":"active" if permitted else "hold"}


def discard(conn,data):
    current=curation.draft(conn,data)
    if current["disposition"]!="pending":
        raise BusinessError("Published suggestion cannot be discarded as a draft")
    reason=value(data,"reason",minimum=5)
    conn.execute("UPDATE shortlist_drafts SET disposition='discarded' WHERE code=?",(current["code"],))
    transition(conn,current["code"],"draft-discarded",reason)
    return {"draft":current["code"],"state":"discarded"}


def history(conn,data):
    key=code(data,"audience")
    audience.active(conn,key)
    result=[]
    for row in conn.execute("SELECT code FROM printed_shortlists WHERE audience=? ORDER BY issued_at DESC,code LIMIT 30",(key,)):
        issue=header(conn,row["code"])
        result.append({"issue":issue["code"],"issued_at":issue["issued_at"],"retracted":issue["withdrawn_at"] is not None,
                       "choices":len(rows(conn,issue["code"]))})
    return {"audience":key,"issued":result}


def circulation_report(conn,data):
    now=integer(data,"as_of")
    count={"active":0,"suppressed":0,"retracted":0,"privacy_revoked":0}
    for record in conn.execute("SELECT code,audience FROM printed_shortlists WHERE issued_at<=? ORDER BY code LIMIT 100",(now,)):
        entry=header(conn,record["code"])
        if entry["withdrawn_at"] is not None:
            count["retracted"]+=1
            continue
        profile=audience.get(conn,record["audience"])
        if not profile["consent"]:
            count["privacy_revoked"]+=1
            continue
        found=visible(conn,{"issue":entry["code"],"as_of":now})
        count["active" if found["status"]=="active" else "suppressed"]+=1
    return {"as_of":now,"issue_counts":count}


def most_recent_sheet(conn,data):
    profile=audience.active(conn,code(data,"audience"))
    now=integer(data,"as_of")
    listing=conn.execute(
        """
        SELECT p.code FROM printed_shortlists p LEFT JOIN shortlist_retractions r ON r.short_code=p.code
        WHERE p.audience=? AND p.issued_at<=? AND r.short_code IS NULL
        ORDER BY p.issued_at DESC,p.code DESC LIMIT 20
        """,(profile["code"],now),
    )
    for paper in listing:
        report=visible(conn,{"issue":paper["code"],"as_of":now})
        if report["status"]=="active":
            return report
    return {"issue":None,"choices":[],"suppressed":[],"status":"hold"}
