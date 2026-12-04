"""Trace decibel-meter calibration faults and quarantine every reading taken in their windows."""
from runtime.errors import BusinessError

from domain.input import code, integer, require_row, transition, value

UNTRUSTED_REASON = "meter_reading_untrusted"
WITHDRAWN_REASON = "meter_reading_withdrawn"


def fault(conn, key):
    return require_row(conn.execute(
        "SELECT * FROM meter_faults WHERE code=?", (key,),
    ).fetchone(), "Meter calibration fault not found")


def affected_readings(conn, meter, start, end):
    return [dict(row) for row in conn.execute(
        """
        SELECT code,showing,version,observed,setup_ref FROM sensory_rechecks
        WHERE setup_ref=? AND observed BETWEEN ? AND ?
        ORDER BY observed,code
        """, (meter, start, end),
    )]


def fault_for_reading(conn, proof):
    """Return the open-or-closed fault covering a reading; recalibration never launders old readings."""
    return conn.execute(
        """
        SELECT code FROM meter_faults
        WHERE meter=? AND window_start<=? AND window_end>=? LIMIT 1
        """, (proof["setup_ref"], proof["observed"], proof["observed"]),
    ).fetchone()


def reading_issue(conn, proof):
    return UNTRUSTED_REASON if fault_for_reading(conn, proof) else None


def record_fault(conn, data):
    key = code(data, "fault")
    meter = code(data, "meter")
    if not conn.execute(
        "SELECT 1 FROM sensory_rechecks WHERE setup_ref=? LIMIT 1", (meter,),
    ).fetchone():
        raise BusinessError("Meter has no registered rehearsal readings to trace")
    moment = integer(data, "recorded_at")
    start = integer(data, "window_start") if "window_start" in data else moment
    end = integer(data, "window_end") if "window_end" in data else moment
    if start > moment:
        raise BusinessError("A late fault report cannot open in the future")
    if end < start:
        raise BusinessError("Fault window cannot end before it starts")
    if conn.execute(
        """
        SELECT 1 FROM meter_faults
        WHERE meter=? AND state='open' AND window_start<=? AND window_end>=? LIMIT 1
        """, (meter, end, start),
    ).fetchone():
        raise BusinessError("Meter already carries an open overlapping fault window")
    reason = value(data, "reason", minimum=4)
    conn.execute(
        "INSERT INTO meter_faults(code,meter,recorded_at,window_start,window_end,reason) VALUES(?,?,?,?,?,?)",
        (key, meter, moment, start, end, reason),
    )
    transition(conn, key, "meter-fault-recorded", reason)
    traced = affected_readings(conn, meter, start, end)
    return {"fault": fault(conn, key), "affected_readings": traced, "affected_count": len(traced)}


def recalibrate(conn, data):
    entry = fault(conn, code(data, "fault"))
    if entry["state"] != "open":
        raise BusinessError("Only an open fault can be closed by a passing recalibration")
    passed_at = integer(data, "passed_at")
    if passed_at < entry["window_end"]:
        raise BusinessError("Recalibration can only pass at or after the fault window end")
    recal_key = code(data, "recalibration")
    ref = code(data, "record_ref")
    conn.execute("UPDATE meter_faults SET state='recalibrated' WHERE code=?", (entry["code"],))
    conn.execute(
        "INSERT INTO meter_recalibrations(code,fault,meter,passed_at,record_ref) VALUES(?,?,?,?,?)",
        (recal_key, entry["code"], entry["meter"], passed_at, ref),
    )
    transition(conn, entry["code"], "meter-recalibrated", ref)
    return {"fault": fault(conn, entry["code"]),
            "recalibration": {"code": recal_key, "fault": entry["code"], "meter": entry["meter"],
                              "passed_at": passed_at, "record_ref": ref}}


def registry(conn, data):
    meter = code(data, "meter") if data.get("meter") is not None else None
    query = """
        SELECT f.*, c.code AS recalibration_code, c.passed_at AS recalibrated_at, c.record_ref AS recalibration_ref
        FROM meter_faults f LEFT JOIN meter_recalibrations c ON c.fault=f.code
        {clause} ORDER BY f.recorded_at, f.code
    """
    rows = conn.execute(query.format(clause="WHERE f.meter=?" if meter else ""),
                        (meter,) if meter else ()).fetchall()
    return {"meter": meter, "faults": [dict(row) for row in rows]}
