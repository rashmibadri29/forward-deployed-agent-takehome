"""The client's document store. It does no permission checks: any caller reads every document.

Every function returns a dict with "status":

  200  ok. search and list_documents return "items" (document details, without the text).
       get_document returns "item", with "text".
  404  no such document.
  503  the system is down. The answer may carry "retry_after": the number of seconds to wait.
  504  the call timed out. search is slow: the first attempt for a search text times out.

Each document has a team, an office and a classification: "internal", "team" or "restricted".
"""
from client.connection import call


def search(text):
    """Documents whose title contains the text (any case)."""
    return call("docstore", "search", text=text)


def list_documents(team):
    """The details of every document that belongs to one team."""
    return call("docstore", "list_documents", team=team)


def get_document(doc_id):
    return call("docstore", "get_document", doc_id=doc_id)
