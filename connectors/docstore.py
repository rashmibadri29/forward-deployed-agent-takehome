"""Connector to the client's document store."""
from client import docstore
from agent_platform.errors import SourceUnavailable
from connectors.base import call_api


def build(config, log):
    return DocstoreConnector(config, log)


class DocstoreConnector:
    def __init__(self, config, log):
        self.retry = config["retry"]
        self.log = log

    def search(self, text):
        response = call_api("docstore", "search", lambda: docstore.search(text), self.retry, self.log)
        if response.get("status") == 404:
            return []
        items = response.get("items")
        if not isinstance(items, list):
            raise SourceUnavailable("docstore", "malformed search response")
        return [document_record(d) for d in items]

    def get_document(self, doc_id):
        response = call_api("docstore", "get_document", lambda: docstore.get_document(doc_id), self.retry, self.log)
        if response.get("status") == 404:
            return []
        item = response.get("item")
        if not isinstance(item, dict):
            raise SourceUnavailable("docstore", "malformed document response")
        return [document_record(item)]


def document_record(document):
    return {"kind": "document", "id": document["doc_id"], "label": document["title"], "data": document}
