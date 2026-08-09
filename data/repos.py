"""Six small repositories, used as the base commit for every task.

They are synthetic and were written for this experiment. They are ordinary Python: what
matters is that files are long enough for a three-line context window to be ambiguous in
places, and that some functions appear twice in a file so a careless anchor can match the
wrong one.
"""

from typing import Dict

from src.repo import Tree

BILLING: Tree = {
    "billing/invoice.py": '''"""Invoice assembly."""

from decimal import Decimal

from billing.tax import tax_for


def line_total(unit_price, quantity):
    return unit_price * quantity


def subtotal(lines):
    total = Decimal("0")
    for line in lines:
        total += line_total(line["unit_price"], line["quantity"])
    return total


def invoice_total(lines, region):
    base = subtotal(lines)
    tax = tax_for(base, region)
    total = base + tax
    return total


def format_total(amount):
    return "%s" % amount
''',
    "billing/tax.py": '''"""Regional tax rates."""

from decimal import Decimal

RATES = {
    "uk": Decimal("0.20"),
    "de": Decimal("0.19"),
    "us": Decimal("0.00"),
}


def rate_for(region):
    return RATES.get(region, Decimal("0.00"))


def tax_for(amount, region):
    return amount * rate_for(region)
''',
}

AUTH: Tree = {
    "auth/tokens.py": '''"""Access token issue and check."""

import time

DEFAULT_TTL_SECONDS = 900


def issue(subject, now=None, ttl=DEFAULT_TTL_SECONDS):
    issued_at = now if now is not None else time.time()
    return {
        "sub": subject,
        "iat": issued_at,
        "exp": issued_at + ttl,
    }


def seconds_remaining(token, now=None):
    current = now if now is not None else time.time()
    return token["exp"] - current


def is_expired(token, now=None):
    return seconds_remaining(token, now) <= 0
''',
    "auth/session.py": '''"""Session lookup."""

from auth.tokens import is_expired


class SessionStore:
    def __init__(self):
        self._sessions = {}

    def put(self, key, token):
        self._sessions[key] = token

    def get(self, key):
        token = self._sessions.get(key)
        if token is None:
            return None
        return token

    def active_keys(self):
        return [key for key, token in self._sessions.items() if not is_expired(token)]
''',
}

CATALOG: Tree = {
    "catalog/search.py": '''"""Product search."""

from catalog.index import ProductIndex


def normalise(term):
    return term.strip().lower()


def search(index, term, limit=20):
    needle = normalise(term)
    hits = []
    for product in index.all():
        if needle in product["name"].lower():
            hits.append(product)
    return hits[:limit]


def search_in_stock(index, term, limit=20):
    hits = search(index, term, limit)
    return [product for product in hits if product["stock"] > 0]


def suggest(index, term):
    return [product["name"] for product in search(index, term, limit=5)]
''',
    "catalog/index.py": '''"""In-memory product index."""


class ProductIndex:
    def __init__(self, products=None):
        self._products = list(products or [])

    def add(self, product):
        self._products.append(product)

    def all(self):
        return list(self._products)

    def size(self):
        return len(self._products)
''',
}

SCHEDULER: Tree = {
    "scheduler/retry.py": '''"""Retry policy."""

BASE_DELAY_SECONDS = 1
MAX_ATTEMPTS = 5


def delay_for(attempt):
    return BASE_DELAY_SECONDS * attempt


def should_retry(attempt, error):
    if attempt >= MAX_ATTEMPTS:
        return False
    return is_transient(error)


def is_transient(error):
    return getattr(error, "transient", False)


def next_attempt(attempt, error):
    if not should_retry(attempt, error):
        return None
    return attempt + 1, delay_for(attempt + 1)
''',
    "scheduler/queue.py": '''"""Work queue."""

from scheduler.retry import next_attempt


class Queue:
    def __init__(self):
        self._items = []

    def push(self, item):
        self._items.append(item)

    def pop(self):
        if not self._items:
            return None
        return self._items.pop(0)

    def requeue(self, item, error):
        plan = next_attempt(item["attempt"], error)
        if plan is None:
            return False
        item["attempt"], item["delay"] = plan
        self.push(item)
        return True
''',
}

INGEST: Tree = {
    "ingest/csvreader.py": '''"""Delimited file reader."""

from ingest.schema import coerce_row


def split_line(line, delimiter=","):
    return line.rstrip("\\n").split(delimiter)


def read_header(handle, delimiter=","):
    first = handle.readline()
    return split_line(first, delimiter)


def read_rows(handle, schema, delimiter=","):
    header = read_header(handle, delimiter)
    rows = []
    for line in handle:
        if not line.strip():
            continue
        values = split_line(line, delimiter)
        rows.append(coerce_row(dict(zip(header, values)), schema))
    return rows
''',
    "ingest/schema.py": '''"""Row coercion."""


def coerce_value(value, kind):
    if kind == "int":
        return int(value)
    if kind == "float":
        return float(value)
    return value


def coerce_row(row, schema):
    out = {}
    for name, kind in schema.items():
        out[name] = coerce_value(row.get(name, ""), kind)
    return out
''',
}

NOTIFY: Tree = {
    "notify/render.py": '''"""Message rendering."""

import string

SUBJECT_LIMIT = 120


def render(template, values):
    return string.Template(template).substitute(values)


def render_subject(template, values):
    subject = render(template, values)
    return subject[:SUBJECT_LIMIT]


def render_body(template, values):
    body = render(template, values)
    return body.strip()


def render_message(subject_template, body_template, values):
    return {
        "subject": render_subject(subject_template, values),
        "body": render_body(body_template, values),
    }
''',
    "notify/send.py": '''"""Delivery."""

from notify.render import render_message


class Outbox:
    def __init__(self):
        self.sent = []

    def send(self, address, subject_template, body_template, values):
        message = render_message(subject_template, body_template, values)
        message["to"] = address
        self.sent.append(message)
        return message

    def count(self):
        return len(self.sent)
''',
}

REPOS: Dict[str, Tree] = {
    "billing": BILLING,
    "auth": AUTH,
    "catalog": CATALOG,
    "scheduler": SCHEDULER,
    "ingest": INGEST,
    "notify": NOTIFY,
}
