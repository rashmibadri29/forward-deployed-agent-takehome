class SourceUnavailable(Exception):
    """A connector raises this when a client system could not answer. The runtime then reports the
    request as source_unavailable."""

    def __init__(self, source, reason=""):
        super().__init__("%s unavailable: %s" % (source, reason))
        self.source = source
        self.reason = reason
