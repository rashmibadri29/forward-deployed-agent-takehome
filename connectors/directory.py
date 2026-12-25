"""Connector to the client's staff directory."""
from client import directory
from agent_platform.errors import SourceUnavailable
from connectors.base import call_api


def build(config, log):
    return DirectoryConnector(config, log)


class DirectoryConnector:
    def __init__(self, config, log):
        self.retry = config["retry"]
        self.log = log
        self.people = {}

    def get_person(self, email):
        key = email.strip().casefold()
        if key not in self.people:
            response = call_api("directory", "get_person", lambda: directory.get_person(email), self.retry, self.log)
            if response.get("status") == 404:
                self.people[key] = []
            elif isinstance(response.get("item"), dict):
                self.people[key] = [person_record(response["item"])]
            else:
                raise SourceUnavailable("directory", "malformed person response")
        return self.people[key]

    def list_team(self, team):
        response = call_api("directory", "list_team", lambda: directory.list_team(team), self.retry, self.log)
        if response.get("status") == 404:
            return []
        if not isinstance(response.get("items"), list):
            raise SourceUnavailable("directory", "malformed team response")
        return [person_record(p) for p in response["items"]]


def person_record(person):
    return {"kind": "person", "id": person["person_id"], "label": person["name"], "data": person}
