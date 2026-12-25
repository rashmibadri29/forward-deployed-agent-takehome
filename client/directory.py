"""The client's staff directory. It does no permission checks.

Every function returns a dict with "status": 200 (with "item" or "items"), 404 (no such person) or 503 (down).

Each person has: person_id, name, email, team, role ("lead" or "employee"), office,
active (does this person work at the firm today?) and mailbox_enabled (does the mailbox still receive
mail? It is kept on for a while after someone leaves). The directory also lists people who have left.
"""
from client.connection import call


def get_person(email):
    return call("directory", "get_person", email=email)


def list_team(team):
    return call("directory", "list_team", team=team)
