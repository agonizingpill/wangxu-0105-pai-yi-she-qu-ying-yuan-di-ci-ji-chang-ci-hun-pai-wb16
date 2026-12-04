"""Record observed screening conditions and filter stale or contradictory evidence."""
from runtime.errors import BusinessError

from domain import meter
from domain.input import boolean, code, integer, require_row, transition
from domain.programming import revision

FRESHNESS=10800


def observation(conn,key):
    return require_row(conn.execute(
        "SELECT * FROM sensory_rechecks WHERE code=?", (key,),
    ).fetchone(),"Sensory screening evidence not found")


def record(conn,data):
    key=code(data,"code")
    showing=code(data,"showing")
    version=integer(data,"version",minimum=1)
    config=revision(conn,showing,version)
    observed=integer(data,"observed")
    maximum=integer(data,"maximum_db",minimum=15,maximum=130)
    lights=integer(data,"aisle_lux",maximum=300)
    caption=boolean(data,"captions_verified")
    flashing=boolean(data,"flashing_seen")
    if observed>config["starts"]:
        raise BusinessError("Rehearsal observation must precede the public screening")
    ref=code(data,"setup_ref")
    conn.execute(
        """
        INSERT INTO sensory_rechecks(code,showing,version,observed,maximum_db,aisle_lux,captions_verified,flashing_seen,setup_ref)
        VALUES(?,?,?,?,?,?,?,?,?)
        """,(key,showing,version,observed,maximum,lights,caption,flashing,ref),
    )
    transition(conn,showing,"sensory-recheck",key)
    return observation(conn,key)


def latest(conn,config,as_of):
    item=conn.execute(
        """
        SELECT * FROM sensory_rechecks WHERE showing=? AND version=? AND observed<=?
        ORDER BY observed DESC,rowid DESC LIMIT 1
        """,(config["showing"],config["version"],as_of),
    ).fetchone()
    return dict(item) if item else None


def issues(conn,config,proof,as_of):
    if not proof:
        return ["missing_rehearsal"]
    reasons=[]
    if meter.reading_issue(conn,proof):
        reasons.append(meter.UNTRUSTED_REASON)
    if as_of-proof["observed"]>FRESHNESS or config["starts"]-proof["observed"]>FRESHNESS:
        reasons.append("rehearsal_expired")
    if proof["maximum_db"]>config["volume_cap"]:
        reasons.append("volume_over_promised_cap")
    if not config["moving_light"] and proof["flashing_seen"]:
        reasons.append("unplanned_flashing")
    if config["arrangement"]=="gentle" and proof["aisle_lux"]<5:
        reasons.append("gentle_aisle_too_dark")
    return reasons


def proof_for(conn,config,as_of):
    proof=latest(conn,config,as_of)
    problem=issues(conn,config,proof,as_of)
    if problem:
        raise BusinessError("Current screening rehearsal failed: "+", ".join(problem))
    return proof


def describe(conn,data):
    config=revision(conn,code(data,"showing"),integer(data,"version",minimum=1))
    moment=integer(data,"as_of")
    witnessed=latest(conn,config,moment)
    return {"showing":config["showing"],"version":config["version"],"observed":witnessed,
            "problems":issues(conn,config,witnessed,moment)}


def eligible_for_audience(config,proof,audience):
    violations=[]
    if proof["maximum_db"]>audience["ceiling_db"]:
        violations.append("audience_volume_limit")
    if proof["aisle_lux"]<audience["aisle_minimum"]:
        violations.append("audience_aisle_light_minimum")
    if audience["no_flash"] and (config["moving_light"] or proof["flashing_seen"]):
        violations.append("audience_requires_no_flashing")
    if audience["captions"] and not proof["captions_verified"]:
        violations.append("audience_requires_caption_rehearsal")
    if audience["step_free"] and config["route_family"]!="step_free":
        violations.append("audience_requires_step_free_route")
    return violations


def station_log(conn,data):
    config=revision(conn,code(data,"showing"),integer(data,"version",minimum=1))
    verified=[dict(row) for row in conn.execute(
        """
        SELECT * FROM sensory_rechecks WHERE showing=? AND version=? ORDER BY observed DESC,rowid DESC LIMIT 20
        """,(config["showing"],config["version"]),
    )]
    return {"configured_cap":config["volume_cap"],"planned_light_effect":bool(config["moving_light"]),
            "arrangement":config["arrangement"],"setup_checks":verified}


def compare_rehearsals(conn,data):
    first=observation(conn,code(data,"earlier"))
    next_one=observation(conn,code(data,"later"))
    identity=("showing","version")
    if any(first[name]!=next_one[name] for name in identity) or first["observed"]>=next_one["observed"]:
        raise BusinessError("Compare successive measurements for the same exact screening revision")
    config=revision(conn,first["showing"],first["version"])
    older=issues(conn,config,first,next_one["observed"])
    current=issues(conn,config,next_one,next_one["observed"])
    return {"showing":first["showing"],"version":first["version"],
            "volume_delta_db":next_one["maximum_db"]-first["maximum_db"],
            "aisle_delta_lux":next_one["aisle_lux"]-first["aisle_lux"],
            "resolved":sorted(set(older)-set(current)),
            "unresolved":current}


def monitor(conn,data):
    moment=integer(data,"as_of")
    notices=[]
    active=conn.execute("SELECT code,active FROM event_showings WHERE state='open' AND active IS NOT NULL ORDER BY code")
    for row in active:
        config=revision(conn,row["code"],row["active"])
        if config["starts"]<moment:
            continue
        found=latest(conn,config,moment)
        problems=issues(conn,config,found,moment)
        if problems:
            notices.append({"showing":row["code"],"version":row["active"],"problems":problems})
    return {"rehearsals_to_repeat":notices}


def rehearsal_queue(conn,data):
    as_of=integer(data,"as_of")
    venue=code(data,"venue")
    jobs=[]
    items=conn.execute(
        """
        SELECT e.code,e.active,r.version FROM event_showings e JOIN showing_revisions r ON r.showing=e.code
        WHERE e.state='open' AND r.venue=? AND r.starts>=? AND
          (r.version=e.active OR r.version=(SELECT MAX(version) FROM showing_revisions WHERE showing=e.code))
        ORDER BY r.starts,e.code,r.version
        """,(venue,as_of),
    )
    for item in items:
        config=revision(conn,item["code"],item["version"])
        witness=latest(conn,config,as_of)
        if errors:=issues(conn,config,witness,as_of):
            jobs.append({"showing":item["code"],"version":item["version"],
                         "duty":"public" if item["active"]==item["version"] else "draft",
                         "starts":config["starts"],"problems":errors})
    return {"venue":venue,"as_of":as_of,"needs_rehearsal":jobs}
