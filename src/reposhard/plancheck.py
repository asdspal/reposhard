"""EXPLAIN plan operator extraction (schema relate.plan/v1)."""


def _collect_operators(node, out):
    if isinstance(node, dict):
        op = node.get("operator")
        if isinstance(op, str):
            out.append(op)
        for value in node.values():
            if isinstance(value, (dict, list)):
                _collect_operators(value, out)
    elif isinstance(node, list):
        for item in node:
            _collect_operators(item, out)


def plan_operators(conn, statement, params):
    """Return the operator names of the EXPLAIN plan for statement.

    The plan is read from ResultSummary.plan of an EXPLAIN-prefixed statement,
    as spike S-6 did (1_blueprint/spikes/explain_expand_probe.py).
    """
    cur = conn.cursor()
    cur.execute("EXPLAIN " + statement, params)
    summary = cur.consume()
    operators = []
    _collect_operators(summary.plan, operators)
    return operators
