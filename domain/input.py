"""Decode the small command protocol shared by the caption desk."""
import re

from runtime.errors import BusinessError


def value(body, name, minimum=1, maximum=80):
    raw = body.get(name)
    if not isinstance(raw, str) or not minimum <= len(raw.strip()) <= maximum:
        raise BusinessError(f"{name} must be a string of length {minimum} to {maximum}", 400)
    return raw.strip()


def code(body, name):
    raw = value(body, name, maximum=54)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", raw):
        raise BusinessError(f"{name} must contain a valid desk identifier", 400)
    return raw


def integer(body, name, minimum=0, maximum=172800):
    raw = body.get(name)
    if type(raw) is not int or not minimum <= raw <= maximum:
        raise BusinessError(f"{name} must be an integer from {minimum} to {maximum}", 400)
    return raw


def choice(body, name, choices):
    raw = value(body, name)
    if raw not in choices:
        raise BusinessError(f"{name} must be one of {', '.join(sorted(choices))}", 400)
    return raw


def boolean(body, name):
    raw = body.get(name)
    if type(raw) is not bool:
        raise BusinessError(f"{name} must be a boolean", 400)
    return raw


def rows(body, name, bound):
    result = body.get(name)
    if not isinstance(result, list) or not 1 <= len(result) <= bound:
        raise BusinessError(f"{name} must have one to {bound} entries", 400)
    return result


def require_row(item, message):
    if not item:
        raise BusinessError(message, 404)
    return dict(item)


def transition(conn, subject, event, detail):
    conn.execute(
        "INSERT INTO cinema_desk_events(subject,transition,detail) VALUES(?,?,?)",
        (subject, event, detail),
    )
