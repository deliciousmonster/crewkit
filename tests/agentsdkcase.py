"""Shared fixtures for the agent-sdk tests."""

import json
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"
CLI_VERSION = "2.1.326"
ACCOUNTS = FIXTURES / "accounts" / CLI_VERSION

# A written list, not names recorded from a machine: shell, toolchain, cloud, proxy and every provider switch.
PARENT_ENV = {
    "HOME": "/home/example", "USER": "example", "LOGNAME": "example", "PATH": "/usr/bin:/bin",
    "TMPDIR": "/tmp/example", "LANG": "en_US.UTF-8", "TZ": "UTC", "SHELL": "/bin/zsh", "TERM": "xterm",
    "PWD": "/work", "EDITOR": "vi", "PYTHONPATH": "/work/src", "VIRTUAL_ENV": "/work/.venv",
    "UV_CACHE_DIR": "/cache/uv", "GOPATH": "/go", "JAVA_HOME": "/jdk", "SSH_AUTH_SOCK": "/tmp/ssh",
    "DATABRICKS_HOST": "https://example.cloud.databricks.com", "MLFLOW_TRACKING_URI": "databricks",
    "ANTHROPIC_API_KEY": "sk-ant-parent-canary", "ANTHROPIC_AUTH_TOKEN": "parent-token-canary",
    "ANTHROPIC_BASE_URL": "http://127.0.0.1:9", "ANTHROPIC_MODEL": "claude-example",
    "ANTHROPIC_CUSTOM_HEADERS": "X-Example: 1", "CLAUDE_CONFIG_DIR": "/tmp/empty",
    "CLAUDE_CODE_USE_BEDROCK": "1", "CLAUDE_CODE_USE_VERTEX": "1", "CLAUDE_CODE_USE_FOUNDRY": "1",
    "CLAUDE_CODE_USE_ANTHROPIC_AWS": "1", "CLAUDECODE": "1", "AWS_PROFILE": "example",
    "AWS_REGION": "us-east-1", "CLOUD_ML_REGION": "us-east5", "GOOGLE_APPLICATION_CREDENTIALS": "/k.json",
    "GCLOUD_PROJECT": "example", "VERTEX_REGION_CLAUDE_4_5_HAIKU": "us-east5", "AZURE_API_KEY": "az",
    "HTTP_PROXY": "http://proxy:1", "https_proxy": "http://proxy:2", "ALL_PROXY": "socks5://proxy:3",
    "NODE_OPTIONS": "--require /tmp/x.js", "NODE_EXTRA_CA_CERTS": "/tmp/ca.pem",
}
ALLOWLIST = {"HOME", "USER", "LOGNAME", "PATH", "TMPDIR", "LANG", "TZ"}


def account(name: str) -> object:
    return json.loads((ACCOUNTS / f"{name}.json").read_text(encoding="utf-8"))["account"]
