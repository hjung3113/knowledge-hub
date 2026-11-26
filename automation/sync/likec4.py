"""Re-pin the shared platform model alongside the pages that embed it."""

import re
from urllib.parse import quote

from automation.sync.artifacts import PLATFORM_MODEL, check_location
from automation.sync.inputs import git_impact
from scripts.source_refs import git_fields
from scripts.validate_docs import SOURCE_LINES, diagram_git_ref

GIT_LINK = re.compile(
    r"""^[ \t]*link[ \t]+['"]?(?P<url>https://github\.com/[^/\s]+/[^/\s]+/blob/[^\s'"]+)""",
    re.MULTILINE,
)


def repin_platform_model(root, tree, impact, repo, base_blobs, head_blobs, renames):
    path = root / PLATFORM_MODEL
    if not path.exists() or impact["base"] == impact["head"]:
        return
    check_location(path)
    original = path.read_bytes().decode("utf-8")
    repository, base, head = (impact[key] for key in ("repository", "base", "head"))
    verified_urls = {}

    def replace(match):
        url = match["url"]
        if url in verified_urls:
            return match[0].replace(url, verified_urls[url], 1)
        try:
            fields = diagram_git_ref(url)
            if fields["repo"].lower() != repository.lower():
                return match[0]
            if fields["rev"] != base:
                raise ValueError(f"citation does not match the base revision {base}")
            locator = {"ref": url, "path": fields["path"]}
            if "lines" in fields:
                lines = SOURCE_LINES.fullmatch(fields["lines"])
                if lines is None:
                    raise ValueError("invalid citation line range")
                locator["start_line"] = int(lines[1])
                if lines[2]:
                    locator["end_line"] = int(lines[2])
            old_hash, new_hash, relocated = git_impact(repo, locator, base_blobs, head_blobs, renames)
            if new_hash is None:
                raise ValueError("citation is missing at the new revision")
            if old_hash != new_hash:
                raise ValueError("cited bytes changed and need review")
        except ValueError as exc:
            raise ValueError(f"LikeC4 {PLATFORM_MODEL}: cannot re-pin {url}: {exc}") from exc

        new_fields = git_fields(dict(relocated, repository=fields["repo"], revision=head))
        replacement = f"https://github.com/{fields['repo']}/blob/{head}/{quote(new_fields['path'])}"
        if "lines" in new_fields:
            replacement += f"#{new_fields['lines']}"
        verified_urls[url] = replacement
        return match[0].replace(url, replacement, 1)

    updated = GIT_LINK.sub(replace, original)
    if updated != original:
        target = tree / PLATFORM_MODEL
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(updated.encode("utf-8"))
