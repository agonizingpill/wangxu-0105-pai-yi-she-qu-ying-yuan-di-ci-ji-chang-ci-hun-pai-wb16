"""Keep explicitly volunteered requirements and time availability out of public programs."""
from runtime.errors import BusinessError

from domain.input import boolean, code, integer, require_row, rows, transition, value


def get(conn,key):
    return require_row(conn.execute(
        "SELECT * FROM audience_profiles WHERE code=?",(key,),
    ).fetchone(),"Opted-in cinema audience profile not found")


def preferences(conn,key):
    profile=get(conn,key)
    themes={item["theme"]:item["preference"] for item in conn.execute(
        "SELECT theme,preference FROM audience_themes WHERE audience=? ORDER BY theme",(key,),
    )}
    intervals=[dict(item) for item in conn.execute(
        "SELECT opens,closes FROM audience_windows WHERE audience=? ORDER BY opens",(key,),
    )]
    return {**profile,"themes":themes,"intervals":intervals}


def validate_windows(items):
    result=[]
    for item in items:
        if not isinstance(item,dict):
            raise BusinessError("Availability entries must be objects",400)
        start,finish=integer(item,"opens"),integer(item,"closes")
        if finish-start<300:
            raise BusinessError("An available window must span at least five minutes")
        result.append((start,finish))
    result.sort()
    if any(start<previous[1] for previous,(start,_) in zip(result,result[1:])):
        raise BusinessError("Audience availability windows must be disjoint")
    return result


def validate_themes(items):
    themes={}
    for item in items:
        if not isinstance(item,dict):
            raise BusinessError("Theme preferences must be objects",400)
        label=code(item,"theme")
        if label in themes:
            raise BusinessError("A theme may be declared only once")
        themes[label]=integer(item,"preference",minimum=1,maximum=5)
    return sorted(themes.items())


def update(conn,data):
    key=code(data,"audience")
    revision=integer(data,"version")
    previous=conn.execute("SELECT version FROM audience_profiles WHERE code=?",(key,)).fetchone()
    if revision!=(previous["version"] if previous else 0):
        raise BusinessError("Audience preference revision changed")
    opts=(boolean(data,"consent"),integer(data,"ceiling_db",minimum=25,maximum=100),
          integer(data,"aisle_minimum",maximum=300),boolean(data,"no_flash"),
          boolean(data,"step_free"),boolean(data,"captions"))
    intervals=validate_windows(rows(data,"windows",12))
    themes=validate_themes(rows(data,"themes",10))
    conn.execute(
        """
        INSERT INTO audience_profiles(code,consent,ceiling_db,aisle_minimum,no_flash,step_free,captions,version)
        VALUES(?,?,?,?,?,?,?,?)
        ON CONFLICT(code) DO UPDATE SET consent=excluded.consent,ceiling_db=excluded.ceiling_db,
          aisle_minimum=excluded.aisle_minimum,no_flash=excluded.no_flash,step_free=excluded.step_free,
          captions=excluded.captions,version=excluded.version
        """,(key,*opts,revision+1),
    )
    conn.execute("DELETE FROM audience_windows WHERE audience=?",(key,))
    conn.execute("DELETE FROM audience_themes WHERE audience=?",(key,))
    conn.executemany("INSERT INTO audience_windows VALUES(?,?,?)",[(key,start,end) for start,end in intervals])
    conn.executemany("INSERT INTO audience_themes VALUES(?,?,?)",[(key,theme,score) for theme,score in themes])
    transition(conn,key,"preference-revision",str(revision+1))
    return preferences(conn,key)


def active(conn,key):
    record=preferences(conn,key)
    if not record["consent"]:
        raise BusinessError("Audience did not opt in to personalized cinema suggestions")
    return record


def revoke(conn,data):
    record=get(conn,code(data,"audience"))
    if not record["consent"]:
        return record
    conn.execute("UPDATE audience_profiles SET consent=0,version=version+1 WHERE code=?",(record["code"],))
    conn.execute("UPDATE shortlist_drafts SET disposition='discarded' WHERE audience=? AND disposition='pending'",
                 (record["code"],))
    transition(conn,record["code"],"audience-opted-out","unissued recommendations suppressed")
    return get(conn,record["code"])


def time_fit(profile,session):
    return any(interval["opens"]<=session["starts"]<session["ends"]<=interval["closes"]
               for interval in profile["intervals"])


def watch_history(conn,key):
    return {
        row["theme"]:(row["choice"],row["n"])
        for row in conn.execute(
            """
            SELECT theme,SUM(chosen) AS choice,COUNT(*) AS n FROM preference_observations
            WHERE audience=? GROUP BY theme
            """,(key,),
        )
    }


def summarize(conn,data):
    record=active(conn,code(data,"audience"))
    totals=watch_history(conn,record["code"])
    return {
        "audience":record["code"],"version":record["version"],
        "declared":[{"theme":theme,"preference":score,"observations":totals.get(theme,(0,0))[1]}
                    for theme,score in sorted(record["themes"].items())],
        "available_windows":len(record["intervals"]),
    }


def record_choice(conn,data):
    audience_key=code(data,"audience")
    active(conn,audience_key)
    issued=code(data,"shortlist")
    showing=code(data,"showing")
    row=conn.execute(
        """
        SELECT p.audience,f.theme FROM printed_shortlists p JOIN shortlist_choices c ON c.short_code=p.code
        JOIN event_showings s ON s.code=c.showing JOIN licensed_films f ON f.code=s.film
        LEFT JOIN shortlist_retractions r ON r.short_code=p.code
        WHERE p.code=? AND c.showing=? AND r.short_code IS NULL
        """,(issued,showing),
    ).fetchone()
    if not row or row["audience"]!=audience_key:
        raise BusinessError("Feedback must cite this audience's actual unretracted printed suggestion")
    choice=boolean(data,"chosen")
    ref=code(data,"receipt")
    conn.execute("INSERT INTO preference_observations(receipt,audience,theme,chosen,shortlist,showing) VALUES(?,?,?,?,?,?)",
                 (ref,audience_key,row["theme"],choice,issued,showing))
    return {"reference":ref,"theme":row["theme"],"chosen":choice}
