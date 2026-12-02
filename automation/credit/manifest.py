"""Project selected documents onto their published pin in impact format."""

from automation.sync.artifacts import input_hash, validate_impact


def audit_manifest(impact, selected, batch_date):
    # Membership marks audit targets. Keep the impact decision faithful to their unchanged evidence.
    pin = impact["base"]
    documents = []
    for doc in selected:
        if doc["decision"] != "unaffected":
            raise ValueError("audit requires an unaffected document")
        sources = [
            dict(source, classification="unchanged", new=dict(source["old"]))
            for source in doc["sources"]
        ]
        documents.append(dict(doc, sources=sources))
    manifest = dict(
        batch_date=batch_date, repository=impact["repository"], base=pin, head=pin,
        decision="skip", pr_numbers=[], commits=[], changed_paths=[], remove_paths=[],
        documents=documents, storybook=impact["storybook"],
    )
    manifest["input_hash"] = input_hash(manifest)
    validate_impact(manifest)
    return manifest
