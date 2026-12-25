"""One module per client system. Each has build(config, log), which returns an object whose methods are
the tools' functions. A function returns a list of records:

    {"kind": "crm_account", "id": "AC-0101", "label": "a short name", "data": {the record as the system gave it}}

and raises agent_platform.errors.SourceUnavailable when the system could not answer.
"""
