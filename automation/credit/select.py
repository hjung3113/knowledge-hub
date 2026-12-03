"""Select unchanged documents by how long they have waited for an audit."""

from datetime import datetime

from automation.sync.journal import KST


def select_documents(impact, history, limit):
    latest = {}
    for entry in history.values():
        if entry["job_kind"] == "credit_use":
            doc_id = entry["doc_id"]
            if recorded_at := entry.get("recorded_at"):
                attempt = datetime.fromisoformat(recorded_at.upper())
            else:
                attempt = datetime.fromisoformat(entry["batch_date"]).replace(tzinfo=KST)
            latest[doc_id] = max(attempt, latest.get(doc_id, attempt))

    def rank(doc):
        doc_id = doc["doc_id"]
        return doc_id in latest, latest.get(doc_id), doc_id

    candidates = (doc for doc in impact["documents"] if doc["decision"] == "unaffected")
    return sorted(candidates, key=rank)[:max(0, limit)]
