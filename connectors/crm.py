"""Connector to the client's CRM: accounts, contacts and notes."""
from agent_platform.errors import SourceUnavailable
from client import clock, crm, env
from connectors.base import call_api


def build(config, log):
    return CRMConnector(config, log)


class CRMConnector:
    def __init__(self, config, log):
        self.retry = config["retry"]
        self.log = log
        self.token = None
        self.refresh_token = None
        self.expires_at = 0

    # ---- signing in

    def _sign_in(self):
        secrets = env.credentials()
        response = call_api("crm", "token", lambda: crm.token(secrets["client_id"], secrets["client_secret"]),
                            self.retry, self.log)
        if not isinstance(response.get("access_token"), str) or not response["access_token"] \
                or not isinstance(response.get("refresh_token"), str) or not response["refresh_token"] \
                or not isinstance(response.get("expires_in"), (int, float)) \
                or isinstance(response.get("expires_in"), bool) or response["expires_in"] <= 0:
            raise SourceUnavailable("crm", "invalid token response")
        self.refresh_token = response["refresh_token"]
        self._keep(response)

    def _renew(self):
        response = call_api("crm", "refresh", lambda: crm.refresh(self.refresh_token), self.retry, self.log)
        if not isinstance(response.get("access_token"), str) or not response["access_token"] \
                or not isinstance(response.get("expires_in"), (int, float)) \
                or isinstance(response.get("expires_in"), bool) or response["expires_in"] <= 0:
            self.log.error("crm refresh failed: status %s", response.get("status"))
            raise SourceUnavailable("crm", "the token could not be renewed")
        self._keep(response)

    def _keep(self, response):
        self.token = response["access_token"]
        self.expires_at = clock.now() + response["expires_in"]
        self.log.info("crm authentication succeeded")

    def _access_token(self):
        if self.token is None:
            self._sign_in()
        elif clock.now() >= self.expires_at - 5:
            self._renew()
        return self.token

    # ---- calling

    def _call(self, name, function, **params):
        token = self._access_token()
        safe_params = {k: v for k, v in params.items() if k not in ("access_token", "refresh_token", "client_secret")}
        self.log.debug("crm %s params=%s", name, safe_params)
        return call_api("crm", name, lambda: function(self.token, **params), self.retry, self.log,
                        renew=self._renew)

    def _list(self, name, function, **params):
        items, cursor, cursors = [], None, set()
        while True:
            response = self._call(name, function, cursor=cursor, **params)
            if response.get("status") == 404:
                return []
            page = response.get("items")
            if not isinstance(page, list):
                raise SourceUnavailable("crm", "malformed list response")
            items.extend(page)
            cursor = response.get("next_cursor")
            if not cursor:
                return items
            if not isinstance(cursor, str) or cursor in cursors:
                raise SourceUnavailable("crm", "invalid or repeated pagination cursor")
            cursors.add(cursor)

    # ---- the tools

    def list_accounts(self, owner_team):
        return [account_record(a) for a in self._list("list_accounts", crm.list_accounts, owner_team=owner_team)]

    def search_accounts(self, text):
        if not isinstance(text, str):
            raise SourceUnavailable("crm", "invalid account search text")
        return [account_record(a) for a in self._list("search_accounts", crm.search_accounts, text=text)]

    def get_account(self, account_id):
        response = self._call("get_account", crm.get_account, account_id=account_id)
        if response.get("status") == 404:
            return []
        item = response.get("item")
        if not isinstance(item, dict):
            raise SourceUnavailable("crm", "malformed account response")
        return [account_record(item)]

    def list_contacts(self, account_id):
        return [{"kind": "crm_contact", "id": c["contact_id"],
                 "label": "%s (%s)" % (c["name"], account_id), "data": c}
                for c in self._list("list_contacts", crm.list_contacts, account_id=account_id)]

    def list_notes(self, account_id):
        return [{"kind": "crm_note", "id": n["note_id"], "label": n["subject"], "data": n}
                for n in self._list("list_notes", crm.list_notes, account_id=account_id)]


def account_record(account):
    return {"kind": "crm_account", "id": account["account_id"], "label": account["name"], "data": account}
