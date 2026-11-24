"""Run Hub Git commands with scoped authentication and no model credentials."""

import base64
import os
import subprocess


def hub_git(root, *args, check=True):
    credentials = {"GH_TOKEN", "GITHUB_TOKEN", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"}
    env = {key: value for key, value in os.environ.items() if key not in credentials}
    if args[0] in {"fetch", "ls-remote", "push"} and (token := os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")):
        index = int(env.get("GIT_CONFIG_COUNT", "0"))
        encoded = base64.b64encode(f"x-access-token:{token}".encode()).decode("ascii")
        env["GIT_CONFIG_COUNT"] = str(index + 1)
        env[f"GIT_CONFIG_KEY_{index}"] = "http.https://github.com/.extraheader"
        env[f"GIT_CONFIG_VALUE_{index}"] = f"AUTHORIZATION: basic {encoded}"
    return subprocess.run(
        ["git", "--no-replace-objects", "--literal-pathspecs", "-c", "core.hooksPath=/dev/null", *args],
        cwd=root, env=env, check=check, capture_output=True, text=True,
    )
