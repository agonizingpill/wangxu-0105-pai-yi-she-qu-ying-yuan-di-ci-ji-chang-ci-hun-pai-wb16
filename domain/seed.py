"""Prepare the fictional Reed Hall screening program and audience controls."""
from runtime.errors import BusinessError

from domain import curation, meter, programming, sensory_review, shortlist_release

AUDIENCE="REED-GUEST"
AS_OF=17500
PERFORMANCES=(
    ("FOG-18","FOG-FILM","薄雾回岸","nature", "HALL-A",18000,18900,"gentle",41,19),
    ("PINE-19","PINE-FILM","松针来信","letters","HALL-A",19300,20200,"gentle",46,17),
    ("WATER-20","WATER-FILM","河心纸船","nature","HALL-B",20400,21300,"gentle",43,22),
    ("TOYS-21","TOYS-FILM","木匣小戏","drama","HALL-B",22000,22900,"regular",54,14),
    ("STEPS-22","STEPS-FILM","老础小径","letters","HALL-C",23200,24100,"gentle",41,19),
)


def seed(conn):
    conn.executemany(
        "INSERT OR IGNORE INTO cinema_halls VALUES(?,?,?,?)",
        [("HALL-A","芦苇厅",20,"step_free"),("HALL-B","水架厅",28,"step_free"),("HALL-C","楼梯厅",18,"steps")],
    )
    for showing,asset,title,theme,venue,start,end,setup,db,lux in PERFORMANCES:
        conn.execute("INSERT OR IGNORE INTO licensed_films VALUES(?,?,?,?)",
                     (asset,title,theme,10))
        right="RIGHT-"+asset
        conn.execute(
            "INSERT OR IGNORE INTO playback_rights(code,film,venue,opens,expires,state) VALUES(?,?,?,?,?,'valid')",
            (right,asset,venue,15000,30000),
        )
        conn.execute("INSERT OR IGNORE INTO event_showings(code,film,active) VALUES(?,?,1)",(showing,asset))
        conn.execute(
            """
            INSERT OR IGNORE INTO showing_revisions(showing,version,venue,permit,starts,ends,volume_cap,moving_light,intermission,arrangement)
            VALUES(?,1,?,?,?,?,60,0,0,?)
            """,(showing,venue,right,start,end,setup),
        )
        conn.execute(
            "INSERT OR IGNORE INTO sensory_rechecks VALUES(?,?,1,17300,?,?,1,0,?)",
            (f"CHECK-{showing}",showing,db,lux,f"PROBE-{showing}"),
        )
    conn.execute("INSERT OR IGNORE INTO audience_profiles VALUES(?,1,55,12,1,1,1,1)",(AUDIENCE,))
    conn.execute("INSERT OR IGNORE INTO audience_windows VALUES(?,16000,25000)",(AUDIENCE,))
    conn.executemany("INSERT OR IGNORE INTO audience_themes VALUES(?,?,?)",
                     [(AUDIENCE,key,val) for key,val in (("nature",5),("letters",4),("drama",2))])
    conn.executemany(
        "INSERT OR IGNORE INTO preference_observations(receipt,audience,theme,chosen) VALUES(?,?,?,?)",
        [(f"CH-N{i}",AUDIENCE,"nature",int(i<8)) for i in range(10)]+
        [(f"CH-L{i}",AUDIENCE,"letters",int(i<7)) for i in range(10)],
    )
    return {"published_showings":len(PERFORMANCES),"audiences":1,"rehearsals":len(PERFORMANCES)}


def demo(conn):
    found=curation.create(conn,{"draft":"QUIET-FIRST","audience":AUDIENCE,"as_of":AS_OF,"max_items":3})
    moved=programming.stage(conn,{"showing":"FOG-18","previous_version":1,"venue":"HALL-A",
                 "permit":"RIGHT-FOG-FILM","starts":18100,"ends":19000,"volume_cap":57,
                 "moving_light":False,"intermission":False,"arrangement":"gentle"})
    unchanged=curation.filter_comparison(conn,{"draft":"QUIET-FIRST","as_of":AS_OF})
    sheet=shortlist_release.issue(conn,{"draft":"QUIET-FIRST","issue":"SHEET-FIRST","proof":"RIVER-PAGE1","as_of":AS_OF})
    programming.retract_right(conn,{"permit":"RIGHT-FOG-FILM","version":1,"reason":"示例片权收回"})
    current=shortlist_release.visible(conn,{"issue":"SHEET-FIRST","as_of":AS_OF})
    error=""
    try:
        shortlist_release.issue(conn,{"draft":"QUIET-FIRST","issue":"SHEET-SECOND","proof":"RIVER-PAGE2","as_of":AS_OF})
    except BusinessError as exc:
        error=str(exc)
    # The decibel meter used on PINE-19 is reported out of calibration; the late report
    # still traces the reading taken inside the drift window and withdraws that signed line.
    traced=meter.record_fault(conn,{"fault":"FAULT-PINE","meter":"PROBE-PINE-19","recorded_at":AS_OF+600,
                                    "window_start":17000,"window_end":17400,"reason":"示例分贝仪失准"})
    withdrawn=shortlist_release.visible(conn,{"issue":"SHEET-FIRST","as_of":AS_OF})
    meter.recalibrate(conn,{"fault":"FAULT-PINE","recalibration":"RECAL-PINE",
                            "passed_at":17450,"record_ref":"CERT-PINE-1"})
    sensory_review.record(conn,{"code":"CHECK-PINE-FRESH","showing":"PINE-19","version":1,"observed":17460,
                                "maximum_db":46,"aisle_lux":17,"captions_verified":True,
                                "flashing_seen":False,"setup_ref":"PROBE-PINE-FRESH"})
    recovered=pine_recovered_snapshot(conn)
    return {"original":found,"staged_revision":moved["version"],"draft_stayed_current":not unchanged["stale"],
            "issued":sheet["issue"]["code"],"after_right_revoked":current,"double_issue_guard":error,
            "meter_fault_traced_readings":traced["affected_count"],
            "signed_sheet_after_meter_fault":withdrawn,
            "old_line_stays_withdrawn":withdrawn_suppressed(withdrawn),
            "recovered_showing":recovered}


def pine_recovered_snapshot(conn):
    options=curation.snapshot(conn,AUDIENCE,AS_OF,3)["options"]
    pine=next((row for row in options if row["showing"]=="PINE-19"),None)
    return {"back_in_recommendations":pine is not None,
            "uses_new_reading":pine["sensory_ref"]=="CHECK-PINE-FRESH" if pine else False}


def withdrawn_suppressed(view):
    return [row for row in view["suppressed"] if row["reason"]=="meter_reading_withdrawn"]
