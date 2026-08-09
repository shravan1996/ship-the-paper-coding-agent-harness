"""Thirty tasks over the six fixture repositories.

Each task carries two things that are usually confused with each other:

* ``edits`` — what the agent actually did in its workspace. Identical in every arm.
* ``gold`` — what the task required. When ``gold_edits`` is set, the agent's edits are
  wrong on purpose: it did competent-looking work on the wrong thing.

``defect`` names the damage applied to the diff the agent typed into its final message.
It never touches ``edits``. That separation is the experiment: the workspace is held
fixed, and only the route from workspace to score changes.

Six of the thirty tasks have a wrong intent (20%), and the defect distribution is
recorded in ``DEFECT_MIX`` below. Both were fixed before the corpus was scored.
"""

from typing import List, NamedTuple, Optional, Tuple

from data.repos import REPOS
from src.repo import Tree, apply_edits

Edit = Tuple[str, str, str]  # (path, find, replace)


class Task(NamedTuple):
    id: str
    repo: str
    requirement: str
    edits: List[Edit]
    defect: str
    gold_edits: Optional[List[Edit]] = None  # set when the agent's intent is wrong

    @property
    def intent_correct(self) -> bool:
        return self.gold_edits is None

    def base(self) -> Tree:
        return REPOS[self.repo]

    def workspace(self) -> Tree:
        """The tree after the agent's edits. The agent's work, before any patch exists."""
        return apply_edits(self.base(), self.edits)

    def gold(self) -> Tree:
        """The tree the task required."""
        return apply_edits(self.base(), self.gold_edits or self.edits)


TASKS: List[Task] = [
    Task(
        id="billing-01",
        repo="billing",
        requirement="Invoice totals must be rounded to two decimal places.",
        edits=[
            (
                "billing/invoice.py",
                "    total = base + tax\n    return total\n",
                '    total = base + tax\n    return total.quantize(Decimal("0.01"))\n',
            )
        ],
        defect="none",
    ),
    Task(
        id="billing-02",
        repo="billing",
        requirement="Add a French VAT rate.",
        edits=[
            (
                "billing/tax.py",
                '    "us": Decimal("0.00"),\n}',
                '    "us": Decimal("0.00"),\n    "fr": Decimal("0.20"),\n}',
            )
        ],
        defect="line_drift",
    ),
    Task(
        id="billing-03",
        repo="billing",
        requirement="Reject negative quantities and format totals to two decimals.",
        edits=[
            (
                "billing/invoice.py",
                "def line_total(unit_price, quantity):\n    return unit_price * quantity\n",
                "def line_total(unit_price, quantity):\n"
                "    if quantity < 0:\n"
                '        raise ValueError("quantity must not be negative")\n'
                "    return unit_price * quantity\n",
            ),
            (
                "billing/invoice.py",
                'def format_total(amount):\n    return "%s" % amount\n',
                'def format_total(amount):\n    return "%.2f" % amount\n',
            ),
        ],
        defect="dropped_hunk",
    ),
    Task(
        id="billing-04",
        repo="billing",
        requirement="Tax must be rounded before it is added to the subtotal.",
        edits=[
            (
                "billing/tax.py",
                "def tax_for(amount, region):\n    return amount * rate_for(region)\n",
                "def tax_for(amount, region):\n"
                '    return (amount * rate_for(region)).quantize(Decimal("0.01"))\n',
            )
        ],
        defect="stale_context",
    ),
    Task(
        id="billing-05",
        repo="billing",
        requirement="Zero-quantity lines must not contribute to the subtotal.",
        # Wrong intent: the agent defended the formatter instead of the accumulator.
        edits=[
            (
                "billing/invoice.py",
                'def format_total(amount):\n    return "%s" % amount\n',
                'def format_total(amount):\n    return "%s" % (amount or 0)\n',
            )
        ],
        gold_edits=[
            (
                "billing/invoice.py",
                '        total += line_total(line["unit_price"], line["quantity"])\n',
                '        if line["quantity"] == 0:\n'
                "            continue\n"
                '        total += line_total(line["unit_price"], line["quantity"])\n',
            )
        ],
        defect="none",
    ),
    Task(
        id="auth-01",
        repo="auth",
        requirement="Default token lifetime is one hour.",
        edits=[("auth/tokens.py", "DEFAULT_TTL_SECONDS = 900", "DEFAULT_TTL_SECONDS = 3600")],
        defect="none",
    ),
    Task(
        id="auth-02",
        repo="auth",
        requirement="Treat a token as expired thirty seconds before its stated expiry.",
        edits=[
            (
                "auth/tokens.py",
                "DEFAULT_TTL_SECONDS = 900\n",
                "DEFAULT_TTL_SECONDS = 900\nCLOCK_SKEW_SECONDS = 30\n",
            ),
            (
                "auth/tokens.py",
                "    return seconds_remaining(token, now) <= 0\n",
                "    return seconds_remaining(token, now) <= CLOCK_SKEW_SECONDS\n",
            ),
        ],
        defect="dropped_hunk",
    ),
    Task(
        id="auth-03",
        repo="auth",
        requirement="Reading an expired session must evict it and return nothing.",
        edits=[
            (
                "auth/session.py",
                "        if token is None:\n            return None\n        return token\n",
                "        if token is None:\n"
                "            return None\n"
                "        if is_expired(token):\n"
                "            del self._sessions[key]\n"
                "            return None\n"
                "        return token\n",
            )
        ],
        defect="tab_indent",
    ),
    Task(
        id="auth-04",
        repo="auth",
        requirement="A caller must not be able to request a token lifetime over one day.",
        # Wrong intent: the agent validated the subject instead of clamping the lifetime.
        edits=[
            (
                "auth/tokens.py",
                "def issue(subject, now=None, ttl=DEFAULT_TTL_SECONDS):\n    issued_at",
                "def issue(subject, now=None, ttl=DEFAULT_TTL_SECONDS):\n"
                "    if not subject:\n"
                '        raise ValueError("subject is required")\n'
                "    issued_at",
            )
        ],
        gold_edits=[
            (
                "auth/tokens.py",
                "def issue(subject, now=None, ttl=DEFAULT_TTL_SECONDS):\n    issued_at",
                "def issue(subject, now=None, ttl=DEFAULT_TTL_SECONDS):\n"
                "    ttl = min(ttl, 86400)\n"
                "    issued_at",
            )
        ],
        defect="crlf",
    ),
    Task(
        id="auth-05",
        repo="auth",
        requirement="Active session keys must come back in a stable order.",
        edits=[
            (
                "auth/session.py",
                "        return [key for key, token in self._sessions.items()"
                " if not is_expired(token)]\n",
                "        return sorted("
                "key for key, token in self._sessions.items() if not is_expired(token))\n",
            )
        ],
        defect="prose_wrapper",
    ),
    Task(
        id="catalog-01",
        repo="catalog",
        requirement="Search must also match a product description.",
        edits=[
            (
                "catalog/search.py",
                '        if needle in product["name"].lower():\n',
                '        if needle in product["name"].lower() or needle in product.get(\n'
                '            "description", ""\n'
                "        ).lower():\n",
            )
        ],
        defect="line_drift",
    ),
    Task(
        id="catalog-02",
        repo="catalog",
        requirement="Search terms with runs of internal whitespace must normalise.",
        edits=[
            (
                "catalog/search.py",
                "def normalise(term):\n    return term.strip().lower()\n",
                'def normalise(term):\n    return " ".join(term.split()).lower()\n',
            )
        ],
        defect="none",
    ),
    Task(
        id="catalog-03",
        repo="catalog",
        requirement="An in-stock search must return up to `limit` in-stock products,"
        " not the in-stock subset of the first `limit` products.",
        # Wrong intent: the agent widened an unrelated suggestion limit.
        edits=[
            (
                "catalog/search.py",
                '    return [product["name"] for product in search(index, term, limit=5)]\n',
                '    return [product["name"] for product in search(index, term, limit=10)]\n',
            )
        ],
        gold_edits=[
            (
                "catalog/search.py",
                "    hits = search(index, term, limit)\n"
                '    return [product for product in hits if product["stock"] > 0]\n',
                "    hits = search(index, term, limit=0)\n"
                '    return [product for product in hits if product["stock"] > 0][:limit]\n',
            )
        ],
        defect="none",
    ),
    Task(
        id="catalog-04",
        repo="catalog",
        requirement="Adding a product with an existing id must be rejected.",
        edits=[
            (
                "catalog/index.py",
                "    def add(self, product):\n        self._products.append(product)\n",
                "    def add(self, product):\n"
                '        if any(existing["id"] == product["id"] for existing in self._products):\n'
                "            return False\n"
                "        self._products.append(product)\n"
                "        return True\n",
            )
        ],
        defect="truncated_hunk",
    ),
    Task(
        id="catalog-05",
        repo="catalog",
        requirement="A limit of zero means no limit.",
        edits=[
            (
                "catalog/search.py",
                "    return hits[:limit]\n",
                "    return hits if limit == 0 else hits[:limit]\n",
            )
        ],
        defect="wrong_path_root",
    ),
    Task(
        id="scheduler-01",
        repo="scheduler",
        requirement="Retry delay must grow exponentially.",
        edits=[
            (
                "scheduler/retry.py",
                "def delay_for(attempt):\n    return BASE_DELAY_SECONDS * attempt\n",
                "def delay_for(attempt):\n    return BASE_DELAY_SECONDS * (2 ** (attempt - 1))\n",
            )
        ],
        defect="none",
    ),
    Task(
        id="scheduler-02",
        repo="scheduler",
        requirement="Retry delay must be capped at sixty seconds.",
        edits=[
            (
                "scheduler/retry.py",
                "MAX_ATTEMPTS = 5\n",
                "MAX_ATTEMPTS = 5\nMAX_DELAY_SECONDS = 60\n",
            ),
            (
                "scheduler/retry.py",
                "    return attempt + 1, delay_for(attempt + 1)\n",
                "    return attempt + 1, min(delay_for(attempt + 1), MAX_DELAY_SECONDS)\n",
            ),
        ],
        # The only task where a defect damages one hunk of two: the other hunk still places.
        defect="stale_context",
    ),
    Task(
        id="scheduler-03",
        repo="scheduler",
        requirement="A timeout must count as a transient error.",
        edits=[
            (
                "scheduler/retry.py",
                'def is_transient(error):\n    return getattr(error, "transient", False)\n',
                "def is_transient(error):\n"
                "    if isinstance(error, TimeoutError):\n"
                "        return True\n"
                '    return getattr(error, "transient", False)\n',
            )
        ],
        defect="stale_context",
    ),
    Task(
        id="scheduler-04",
        repo="scheduler",
        requirement="Only dictionaries may be queued.",
        edits=[
            (
                "scheduler/queue.py",
                "    def push(self, item):\n        self._items.append(item)\n",
                "    def push(self, item):\n"
                "        if not isinstance(item, dict):\n"
                '            raise TypeError("queue items must be dicts")\n'
                "        self._items.append(item)\n",
            )
        ],
        defect="line_drift",
    ),
    Task(
        id="scheduler-05",
        repo="scheduler",
        requirement="Requeueing must not mutate the caller's item.",
        # Wrong intent: the agent tightened the attempt ceiling instead.
        edits=[("scheduler/retry.py", "MAX_ATTEMPTS = 5", "MAX_ATTEMPTS = 3")],
        gold_edits=[
            (
                "scheduler/queue.py",
                '        item["attempt"], item["delay"] = plan\n        self.push(item)\n',
                "        queued = dict(item)\n"
                '        queued["attempt"], queued["delay"] = plan\n'
                "        self.push(queued)\n",
            )
        ],
        defect="tab_indent",
    ),
    Task(
        id="ingest-01",
        repo="ingest",
        requirement="Header cells must be trimmed.",
        edits=[
            (
                "ingest/csvreader.py",
                "    first = handle.readline()\n    return split_line(first, delimiter)\n",
                "    first = handle.readline()\n"
                "    return [cell.strip() for cell in split_line(first, delimiter)]\n",
            )
        ],
        defect="none",
    ),
    Task(
        id="ingest-02",
        repo="ingest",
        requirement="The schema must support a boolean column type.",
        edits=[
            (
                "ingest/schema.py",
                '    if kind == "float":\n        return float(value)\n',
                '    if kind == "float":\n'
                "        return float(value)\n"
                '    if kind == "bool":\n'
                '        return value.strip().lower() in ("1", "true", "yes")\n',
            )
        ],
        defect="truncated_hunk",
    ),
    Task(
        id="ingest-03",
        repo="ingest",
        requirement="Rows from a Windows-authored file must not keep a trailing carriage return.",
        edits=[
            (
                "ingest/csvreader.py",
                '    return line.rstrip("\\n").split(delimiter)\n',
                '    return line.rstrip("\\r\\n").split(delimiter)\n',
            )
        ],
        defect="crlf",
    ),
    Task(
        id="ingest-04",
        repo="ingest",
        requirement="A bad integer must fail with a message naming the value.",
        edits=[
            (
                "ingest/schema.py",
                '    if kind == "int":\n        return int(value)\n',
                '    if kind == "int":\n'
                "        try:\n"
                "            return int(value)\n"
                "        except ValueError:\n"
                '            raise ValueError("expected an integer, got %r" % value)\n',
            )
        ],
        defect="prose_wrapper",
    ),
    Task(
        id="ingest-05",
        repo="ingest",
        requirement="Rows with the wrong number of columns must be skipped.",
        edits=[
            (
                "ingest/csvreader.py",
                "        values = split_line(line, delimiter)\n        rows.append(",
                "        values = split_line(line, delimiter)\n"
                "        if len(values) != len(header):\n"
                "            continue\n"
                "        rows.append(",
            )
        ],
        defect="line_drift",
    ),
    Task(
        id="notify-01",
        repo="notify",
        requirement="A missing template value must not raise.",
        edits=[
            (
                "notify/render.py",
                "def render(template, values):\n"
                "    return string.Template(template).substitute(values)\n",
                "def render(template, values):\n"
                "    return string.Template(template).safe_substitute(values)\n",
            )
        ],
        defect="none",
    ),
    Task(
        id="notify-02",
        repo="notify",
        requirement="Message bodies must be capped at four thousand characters.",
        edits=[
            ("notify/render.py", "SUBJECT_LIMIT = 120\n", "SUBJECT_LIMIT = 120\nBODY_LIMIT = 4000\n"),
            (
                "notify/render.py",
                '        "body": render_body(body_template, values),\n',
                '        "body": render_body(body_template, values)[:BODY_LIMIT],\n',
            ),
        ],
        defect="dropped_hunk",
    ),
    Task(
        id="notify-03",
        repo="notify",
        requirement="Rendered bodies must be truncated to four thousand characters.",
        # Wrong intent: the agent removed blank lines instead of truncating.
        edits=[
            (
                "notify/render.py",
                "    body = render(template, values)\n    return body.strip()\n",
                "    body = render(template, values)\n"
                '    return "\\n".join(line for line in body.strip().split("\\n") if line.strip())\n',
            )
        ],
        gold_edits=[
            (
                "notify/render.py",
                "    body = render(template, values)\n    return body.strip()\n",
                "    body = render(template, values)\n    return body.strip()[:4000]\n",
            )
        ],
        defect="stale_context",
    ),
    Task(
        id="notify-04",
        repo="notify",
        requirement="Sending to an empty address must fail.",
        edits=[
            (
                "notify/send.py",
                "        message = render_message(subject_template, body_template, values)\n",
                "        if not address:\n"
                '            raise ValueError("address is required")\n'
                "        message = render_message(subject_template, body_template, values)\n",
            )
        ],
        defect="tab_indent",
    ),
    Task(
        id="notify-05",
        repo="notify",
        requirement="The outbox count must exclude messages with an empty body.",
        # Wrong intent: the agent gave empty bodies placeholder text instead.
        edits=[
            (
                "notify/render.py",
                "    body = render(template, values)\n    return body.strip()\n",
                "    body = render(template, values)\n"
                '    return body.strip() or "(no content)"\n',
            )
        ],
        gold_edits=[
            (
                "notify/send.py",
                "    def count(self):\n        return len(self.sent)\n",
                "    def count(self):\n"
                '        return len([message for message in self.sent if message["body"]])\n',
            )
        ],
        defect="wrong_path_root",
    ),
]

# Fixed before scoring. Reported so the corpus-level rates can be read as a function of it.
DEFECT_MIX = {
    "none": 8,
    "line_drift": 4,
    "stale_context": 4,
    "dropped_hunk": 3,
    "tab_indent": 3,
    "crlf": 2,
    "prose_wrapper": 2,
    "truncated_hunk": 2,
    "wrong_path_root": 2,
}
