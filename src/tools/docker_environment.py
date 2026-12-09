"""Limit the environment available to the Docker CLI and sandbox containers."""

import os

_CLI_VARIABLES = {
    "PATH", "SYSTEMROOT", "WINDIR", "USERPROFILE", "HOME",
    "APPDATA", "LOCALAPPDATA", "TEMP", "TMP",
    # Docker Desktop on Windows finds CLI plugins such as compose under it.
    "PROGRAMFILES",
}
_PROXY_VARIABLES = ("HTTP_PROXY", "HTTPS_PROXY", "FTP_PROXY", "ALL_PROXY", "NO_PROXY")


def docker_cli_environment() -> dict[str, str]:
    """Keep OS and Docker Desktop discovery without inheriting app credentials."""
    return {key: value for key, value in os.environ.items() if key.upper() in _CLI_VARIABLES}


def disable_container_proxies() -> list[str]:
    """Override proxy environment values Docker can inject from client config."""
    return [
        argument for key in _PROXY_VARIABLES
        for variant in (key, key.lower()) for argument in ("--env", f"{variant}=")
    ]
