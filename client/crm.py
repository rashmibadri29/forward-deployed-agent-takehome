"""The client's CRM: accounts, contacts and notes. It does no permission checks: any valid token reads everything.

Every function returns a dict with "status", as an HTTP API does:

  200  ok. A list call returns "items" and "next_cursor" (None on the last page). get_account returns "item".
  400  bad request (for example a cursor that belongs to another list).
  401  the access token is missing, unknown or expired.
  404  no such record.
  429  too many calls. "retry_after" is the number of seconds to wait.
  503  the system is down. The answer may carry "retry_after", as a 429 does.

Sign in with token(client_id, client_secret): it returns "access_token", "refresh_token" and "expires_in"
(seconds). An access token stops working when it expires. refresh(refresh_token) returns a new one.
Contacts and notes carry a copy of their account's owner_team and office; you may rely on it.
"""
from client.connection import call


def token(client_id, client_secret):
    return call("crm", "token", client_id=client_id, client_secret=client_secret)


def refresh(refresh_token):
    return call("crm", "refresh", refresh_token=refresh_token)


def list_accounts(access_token, owner_team=None, cursor=None):
    """Accounts, optionally only those owned by one team. In pages."""
    return call("crm", "list_accounts", access_token=access_token, owner_team=owner_team, cursor=cursor)


def search_accounts(access_token, text, cursor=None):
    """Accounts whose name contains the text (any case). In pages."""
    return call("crm", "search_accounts", access_token=access_token, text=text, cursor=cursor)


def get_account(access_token, account_id):
    return call("crm", "get_account", access_token=access_token, account_id=account_id)


def list_contacts(access_token, account_id, cursor=None):
    """The contacts of one account. In pages."""
    return call("crm", "list_contacts", access_token=access_token, account_id=account_id, cursor=cursor)


def list_notes(access_token, account_id, cursor=None):
    """The notes written on one account. In pages."""
    return call("crm", "list_notes", access_token=access_token, account_id=account_id, cursor=cursor)
