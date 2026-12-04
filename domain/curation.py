"""Build a feasible, low-stimulation program with bounded novelty and diverse picks."""
from hashlib import sha256
import json

from runtime.dispatch import canonical
from runtime.errors import BusinessError

from domain import audience, programming, sensory_review
from domain.input import code, integer, require_row

WEIGHT_SET="quiet-program-v1"


def theme_score(profile,theme,observations):
    recent=observations.get(theme,(0,0))
    chosen,exposed=recent
    inferred=(chosen+1.5)/(exposed+3)
    declared=profile["themes"].get(theme,2)/5
    return .65*declared+.35*inferred


def leeway(profile,proof):
    quieter=min(1,max(0,(profile["ceiling_db"]-proof["maximum_db"])/30))
    lit=min(1,max(0,(proof["aisle_lux"]-profile["aisle_minimum"])/25))
    return quieter*.10+lit*.06


def options(conn,profile,as_of):
    selections=[]
    rejected={}
    observations=audience.watch_history(conn,profile["code"])
    for config in programming.public_calendar(conn,{"as_of":as_of})["published"]:
        proof=sensory_review.latest(conn,config,as_of)
        problem=sensory_review.issues(conn,config,proof,as_of)
        if config["arrangement"]!="gentle":
            problem.append("non_gentle_configuration")
        if not audience.time_fit(profile,config):
            problem.append("outside_audience_availability")
        if not problem:
            problem.extend(sensory_review.eligible_for_audience(config,proof,profile))
        if problem:
            rejected[config["showing"]]=problem
            continue
        rights=programming.right(conn,config["permit"])
        score=theme_score(profile,config["theme"],observations)+leeway(profile,proof)
        selections.append({
            "showing":config["showing"],"version":config["version"],"title":config["title"],
            "theme":config["theme"],"venue":config["venue"],"permit_version":rights["version"],
            "sensory_ref":proof["code"],"starts":config["starts"],"ends":config["ends"],
            "volume_db":proof["maximum_db"],"aisle_lux":proof["aisle_lux"],"score":round(score,8),
        })
    return selections,rejected,observations


def diversify(pool,limit):
    remaining=sorted(pool,key=lambda item:(-item["score"],item["starts"],item["showing"]))
    selected=[]
    themes=set()
    venues=set()
    while remaining and len(selected)<limit:
        best=max(remaining,key=lambda item: (
            item["score"]+(0.075 if item["theme"] not in themes else 0)+(0.045 if item["venue"] not in venues else 0),
        ))
        remaining=[item for item in remaining if item["title"]!=best["title"]]
        themes.add(best["theme"])
        venues.add(best["venue"])
        selected.append({**best,"rank":len(selected)+1})
    return selected


def snapshot(conn,key,as_of,limit):
    actual=audience.active(conn,key)
    eligible,blocked,history=options(conn,actual,as_of)
    ranked=diversify(eligible,limit)
    fingerprint=sha256(canonical({
        "model":WEIGHT_SET,"profile_version":actual["version"],
        "chosen":ranked,"history":history,
    }).encode()).hexdigest()
    return {"audience":key,"as_of":as_of,"fingerprint":fingerprint,"options":ranked,"blocked":blocked,
            "visibility":"ready" if ranked else "hold","version":actual["version"]}


def create(conn,data):
    key=code(data,"draft")
    audience_key=code(data,"audience")
    moment=integer(data,"as_of")
    limit=integer(data,"max_items",minimum=1,maximum=15)
    report=snapshot(conn,audience_key,moment,limit)
    conn.execute("INSERT INTO shortlist_drafts VALUES(?,?,?,?,?,?,'pending')",
                 (key,audience_key,moment,limit,report["fingerprint"],canonical(report["options"])))
    return {"draft":key,**report}


def draft(conn,data):
    key=code(data,"draft")
    row=require_row(conn.execute("SELECT * FROM shortlist_drafts WHERE code=?",(key,)).fetchone(),
                    "Shortlist draft not found")
    audience.active(conn,row["audience"])
    return row


def describe(conn,data):
    key=code(data,"audience")
    available=audience.active(conn,key)
    moment=integer(data,"as_of")
    candidates,blocked,history=options(conn,available,moment)
    by_theme={}
    for candidate in candidates:
        theme=candidate["theme"]
        by_theme[theme]=by_theme.get(theme,0)+1
    coverage={theme:{"chosen":counts[0],"observations":counts[1]} for theme,counts in sorted(history.items())}
    return {"eligible_by_theme":by_theme,"blocked_showings":blocked,"feedback":coverage,
            "audience_version":available["version"]}


def filter_comparison(conn,data):
    original=draft(conn,data)
    moment=integer(data,"as_of")
    if moment<original["as_of"]:
        raise BusinessError("Recheck cannot precede the shortlist draft")
    fresh=snapshot(conn,original["audience"],moment,original["max_items"])
    previous={item["showing"] for item in json.loads(original["options"])}
    now={item["showing"] for item in fresh["options"]}
    return {"draft":original["code"],"stale":fresh["fingerprint"]!=original["fingerprint"],
            "removed":sorted(previous-now),"added":sorted(now-previous),"blocked":fresh["blocked"]}


def comparison_card(conn,data):
    viewer=audience.active(conn,code(data,"audience"))
    moment=integer(data,"as_of")
    requested=code(data,"showing")
    feasible,blocked,learned=options(conn,viewer,moment)
    for row in feasible:
        if row["showing"]==requested:
            wins,total=learned.get(row["theme"],(0,0))
            return {"showing":requested,"eligible":True,"declared_theme":viewer["themes"].get(row["theme"]),
                    "historical_acceptances":wins,"historical_suggestions":total,
                    "score":row["score"],"screening_revision":row["version"],"latest_rehearsal":row["sensory_ref"]}
    return {"showing":requested,"eligible":False,"reasons":blocked.get(requested,["not_publicly_listed"])}


def programming_mix(conn,data):
    key=code(data,"audience")
    preview=snapshot(conn,key,integer(data,"as_of"),integer(data,"max_items",minimum=1,maximum=15))
    choices=preview["options"]
    venues=sorted({item["venue"] for item in choices})
    themes=sorted({item["theme"] for item in choices})
    gap=None
    ordered=sorted(choices,key=lambda item:item["starts"])
    if len(ordered)>1:
        gap=min(later["starts"]-earlier["ends"] for earlier,later in zip(ordered,ordered[1:]))
    return {"audience":key,"theme_mix":themes,"venues":venues,"minimum_gap":gap,
            "span_seconds":max(item["ends"] for item in choices)-min(item["starts"] for item in choices) if choices else 0,
            "option_ids":[item["showing"] for item in choices]}
