"""Copy-to-group-chat text (S-C, decisions 129, 130).

Pure functions: names and amounts in, plain text out. No Flask, no database,
and no money math: every amount was produced by split.py (or, for a sent
settle-up, read from the runner's database). The only sums are of whole-cent
amounts already produced, which CLAUDE.md allows.
"""

from insights import dollars, plural


def names_list(names):
    """["Alex"] -> "Alex"; ["Alex", "Casey"] -> "Alex and Casey"; three or more
    -> "Alex, Blair and Casey"."""
    names = list(names)
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


def hub_text(group_name, outings, payments):
    """The group hub: open outings, then who pays whom to settle up.

    outings: [{"title", "total_cents", "payers": [names]}] in hub order.
    payments: [(payer, payee, amount_cents)] from split.py, in its order.
    """
    if not outings:
        return f"{group_name}: no open outings. All square for now."
    total = sum(o["total_cents"] for o in outings)
    lines = [f"{group_name}: {plural(len(outings), 'open outing')}, {dollars(total)} in all"]
    lines += [f"- {o['title']}: {dollars(o['total_cents'])}, paid by {names_list(o['payers'])}"
              for o in outings]
    lines.append("")
    if payments:
        lines.append(f"To settle up ({plural(len(payments), 'payment')}):")
        lines += [f"- {payer} pays {payee} {dollars(amount)}" for payer, payee, amount in payments]
    else:
        lines.append("Everyone's even: no payments needed.")
    return "\n".join(lines)


def settle_up_text(group_name, payments, paid, sending=False):
    """A settle-up's requests and which are marked paid (decisions 106-112).

    payments: [(payer, payee, amount_cents)] in step order; paid: one bool each.
    sending: the settle-up hasn't finished sending yet.
    """
    if sending:
        head = f"{group_name} settle-up: still sending requests"
    elif not payments:
        return f"{group_name} settle-up: nothing to pay, everyone was already even."
    elif all(paid):
        head = f"{group_name} settle-up: all {len(payments)} paid"
    else:
        head = f"{group_name} settle-up: {sum(paid)} of {len(payments)} paid"
    lines = [head]
    lines += [f"- {payer} pays {payee} {dollars(amount)}{' (paid)' if done else ''}"
              for (payer, payee, amount), done in zip(payments, paid)]
    waiting = sum(amount for (_, _, amount), done in zip(payments, paid) if not done)
    if waiting and not sending:
        lines.append(f"Still waiting on {dollars(waiting)}.")
    return "\n".join(lines)
