"""Stage cinema sessions, authorize actual film rights, and publish approved revisions."""
from runtime.errors import BusinessError

from domain.input import boolean, choice, code, integer, require_row, transition, value


def hall(conn, key):
    return require_row(conn.execute("SELECT * FROM cinema_halls WHERE code=?", (key,)).fetchone(),"Screening room not found")


def film(conn, key):
    return require_row(conn.execute("SELECT * FROM licensed_films WHERE code=?", (key,)).fetchone(),"Film asset not found")


def right(conn, key):
    return require_row(conn.execute("SELECT * FROM playback_rights WHERE code=?", (key,)).fetchone(),"Projection permission not found")


def show(conn, key):
    return require_row(conn.execute("SELECT * FROM event_showings WHERE code=?", (key,)).fetchone(),"Screening not found")


def revision(conn, key, version):
    return require_row(conn.execute(
        """
        SELECT s.*,f.title,f.theme,h.route_family,h.seat_count
        FROM showing_revisions s JOIN event_showings e ON e.code=s.showing
        JOIN licensed_films f ON f.code=e.film JOIN cinema_halls h ON h.code=s.venue
        WHERE s.showing=? AND s.version=?
        """,(key,version),
    ).fetchone(),"Screening configuration revision not found")


def issue_right(conn,data):
    key=code(data,"code")
    asset=film(conn,code(data,"film"))
    place=hall(conn,code(data,"venue"))
    opens,expires=integer(data,"opens"),integer(data,"expires")
    if expires-opens<asset["minutes"]*60:
        raise BusinessError("Projection right does not cover the film duration")
    conn.execute(
        "INSERT INTO playback_rights(code,film,venue,opens,expires,state) VALUES(?,?,?,?,?,'valid')",
        (key,asset["code"],place["code"],opens,expires),
    )
    return right(conn,key)


def retract_right(conn,data):
    permission=right(conn,code(data,"permit"))
    expected=integer(data,"version",minimum=1)
    if expected!=permission["version"] or permission["state"]!="valid":
        raise BusinessError("Projection permission has already changed")
    reason=value(data,"reason",minimum=4)
    conn.execute("UPDATE playback_rights SET state='revoked',version=version+1 WHERE code=?", (permission["code"],))
    transition(conn,permission["code"],"projection-right-revoked",reason)
    return right(conn,permission["code"])


def authorize(conn, key, screening, config):
    permission=right(conn,key)
    if permission["state"]!="valid" or permission["film"]!=screening["film"] or permission["venue"]!=config["venue"]:
        raise BusinessError("Film and room require their current projection permission")
    if not permission["opens"]<=config["starts"]<config["ends"]<=permission["expires"]:
        raise BusinessError("Screening exceeds the permission window")
    return permission


def create_showing(conn,data):
    key=code(data,"code")
    asset=film(conn,code(data,"film"))
    conn.execute("INSERT INTO event_showings(code,film) VALUES(?,?)",(key,asset["code"]))
    return show(conn,key)


def stage(conn,data):
    key=code(data,"showing")
    screening=show(conn,key)
    if screening["state"]!="open":
        raise BusinessError("A withdrawn screening cannot stage a new arrangement")
    requested=integer(data,"previous_version",maximum=9999)
    current=conn.execute("SELECT COALESCE(MAX(version),0) AS n FROM showing_revisions WHERE showing=?",(key,)).fetchone()["n"]
    if requested!=current:
        raise BusinessError("Screening draft version changed; refresh before staging")
    opens=integer(data,"starts")
    closes=integer(data,"ends")
    room=hall(conn,code(data,"venue"))
    asset=film(conn,screening["film"])
    intermission=boolean(data,"intermission")
    required=asset["minutes"]*60+(180 if intermission else 0)
    if closes-opens<required:
        raise BusinessError("Session does not cover film and elected break")
    permission=code(data,"permit")
    authorize(conn,permission,screening,{"venue":room["code"],"starts":opens,"ends":closes})
    settings=(integer(data,"volume_cap",minimum=25,maximum=100),boolean(data,"moving_light"),
              int(intermission),choice(data,"arrangement",{"gentle","regular"}))
    version=current+1
    conn.execute(
        """
        INSERT INTO showing_revisions(showing,version,venue,permit,starts,ends,volume_cap,moving_light,intermission,arrangement)
        VALUES(?,?,?,?,?,?,?,?,?,?)
        """,(key,version,room["code"],permission,opens,closes,*settings),
    )
    transition(conn,key,"staged",str(version))
    return revision(conn,key,version)


def publish(conn,data):
    key=code(data,"showing")
    entry=show(conn,key)
    version=integer(data,"version",minimum=1)
    if entry["state"]!="open" or (entry["active"] or 0)>=version:
        raise BusinessError("Only a newer staged revision can be published")
    config=revision(conn,key,version)
    authorize(conn, config["permit"], entry, config)
    overlap=conn.execute(
        """
        SELECT 1 FROM event_showings e JOIN showing_revisions s ON s.showing=e.code AND s.version=e.active
        WHERE e.state='open' AND e.code<>? AND s.venue=? AND s.starts<? AND s.ends>? LIMIT 1
        """,(key,config["venue"],config["ends"],config["starts"]),
    ).fetchone()
    if overlap:
        raise BusinessError("Projection room already hosts an overlapping publication")
    from domain.sensory_review import proof_for
    proof_for(conn,config,integer(data,"as_of"))
    conn.execute("UPDATE event_showings SET active=? WHERE code=?",(version,key))
    transition(conn,key,"showing-published",str(version))
    return show(conn,key)


def withdraw(conn,data):
    key=code(data,"showing")
    entry=show(conn,key)
    if entry["state"]!="open":
        raise BusinessError("Screening is already withdrawn")
    transition(conn,key,"showing-withdrawn",value(data,"reason",minimum=4))
    conn.execute("UPDATE event_showings SET state='withdrawn' WHERE code=?",(key,))
    return show(conn,key)


def public_calendar(conn,data):
    after=integer(data,"as_of")
    visible=[]
    for row in conn.execute("SELECT * FROM event_showings WHERE state='open' AND active IS NOT NULL ORDER BY code"):
        config=revision(conn,row["code"],row["active"])
        if config["starts"]<after:
            continue
        try:
            authorize(conn,config["permit"],dict(row),config)
        except BusinessError:
            continue
        visible.append(config)
    return {"published":sorted(visible,key=lambda row:(row["starts"],row["showing"]))}
