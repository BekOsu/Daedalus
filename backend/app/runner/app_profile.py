import asyncio
import json
import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import yaml


@dataclass
class AppProfile:
    type: Literal["standalone", "microservice", "platform-service"] = "standalone"
    uses_keycloak: bool = False
    uses_kong: bool = False
    uses_hermes: bool = False
    uses_postgres: bool = False
    uses_redis: bool = False
    language: Literal["python", "go", "typescript", "rust", "mixed", "unknown"] = "unknown"
    framework: str = "unknown"  # fastapi, gin, nextjs, express, actix, ...
    has_claude_md: bool = False
    networks: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "type": self.type,
            "uses_keycloak": self.uses_keycloak,
            "uses_kong": self.uses_kong,
            "uses_hermes": self.uses_hermes,
            "uses_postgres": self.uses_postgres,
            "uses_redis": self.uses_redis,
            "language": self.language,
            "framework": self.framework,
            "has_claude_md": self.has_claude_md,
            "networks": self.networks,
        }


async def detect_app_profile(repo_url: str, github_token: str | None = None) -> AppProfile:
    """Shallow-clone repo into a temp dir, detect profile, clean up."""
    tmpdir = tempfile.mkdtemp(prefix="daedalus-profile-")
    try:
        clone_url = _inject_token(repo_url, github_token)
        proc = await asyncio.create_subprocess_exec(
            "git", "clone", "--depth", "1", "--quiet", clone_url, tmpdir,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await asyncio.wait_for(proc.wait(), timeout=60)
        return _analyze(Path(tmpdir))
    except (asyncio.TimeoutError, Exception):
        return AppProfile()  # safe default: standalone, no assumptions
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _inject_token(repo_url: str, token: str | None) -> str:
    if not token:
        return repo_url
    # https://github.com/owner/repo → https://x-access-token:TOKEN@github.com/owner/repo
    return re.sub(r"^(https://)", rf"\1x-access-token:{token}@", repo_url)


def _analyze(root: Path) -> AppProfile:
    profile = AppProfile()

    _detect_language(root, profile)
    _detect_compose(root, profile)
    _detect_claude_md(root, profile)
    _classify_type(profile)

    return profile


def _detect_language(root: Path, profile: AppProfile) -> None:
    has_python = (root / "pyproject.toml").exists() or (root / "requirements.txt").exists() or (root / "setup.py").exists()
    has_go = (root / "go.mod").exists()
    has_ts = (root / "package.json").exists()
    has_rust = (root / "Cargo.toml").exists()

    langs = sum([has_python, has_go, has_ts, has_rust])
    if langs > 1:
        profile.language = "mixed"
    elif has_python:
        profile.language = "python"
        profile.framework = _detect_python_framework(root)
    elif has_go:
        profile.language = "go"
        profile.framework = _detect_go_framework(root)
    elif has_ts:
        profile.language = "typescript"
        profile.framework = _detect_ts_framework(root)
    elif has_rust:
        profile.language = "rust"
        profile.framework = _detect_rust_framework(root)


def _detect_python_framework(root: Path) -> str:
    deps = _read_text(root / "requirements.txt") + _read_text(root / "pyproject.toml")
    deps_lower = deps.lower()
    if "fastapi" in deps_lower:
        return "fastapi"
    if "flask" in deps_lower:
        return "flask"
    if "django" in deps_lower:
        return "django"
    return "python"


def _detect_go_framework(root: Path) -> str:
    mod = _read_text(root / "go.mod").lower()
    if "gin-gonic/gin" in mod:
        return "gin"
    if "labstack/echo" in mod:
        return "echo"
    if "gorilla/mux" in mod:
        return "gorilla"
    return "go"


def _detect_ts_framework(root: Path) -> str:
    pkg = _read_json(root / "package.json")
    all_deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    if "next" in all_deps:
        return "nextjs"
    if "react" in all_deps:
        return "react"
    if "express" in all_deps:
        return "express"
    if "fastify" in all_deps:
        return "fastify"
    return "typescript"


def _detect_rust_framework(root: Path) -> str:
    cargo = _read_text(root / "Cargo.toml").lower()
    if "actix-web" in cargo:
        return "actix"
    if "axum" in cargo:
        return "axum"
    if "warp" in cargo:
        return "warp"
    return "rust"


def _detect_compose(root: Path, profile: AppProfile) -> None:
    compose_path = root / "docker-compose.yml"
    if not compose_path.exists():
        compose_path = root / "docker-compose.yaml"
    if not compose_path.exists():
        return

    try:
        compose = yaml.safe_load(compose_path.read_text())
    except Exception:
        return

    if not isinstance(compose, dict):
        return

    # Collect all text content for keyword scanning
    raw = compose_path.read_text().lower()

    # Infrastructure flags
    profile.uses_keycloak = bool(re.search(r"\bkeycloak\b", raw))
    profile.uses_kong = bool(re.search(r"\bkong\b", raw))
    profile.uses_hermes = bool(re.search(r"\bhermes\b", raw))
    profile.uses_postgres = bool(re.search(r"\b(postgres|postgresql)\b", raw))
    profile.uses_redis = bool(re.search(r"\bredis\b", raw))

    # External networks
    networks_section = compose.get("networks", {})
    if isinstance(networks_section, dict):
        for net_name, net_cfg in networks_section.items():
            if isinstance(net_cfg, dict) and net_cfg.get("external"):
                profile.networks.append(net_name)


def _detect_claude_md(root: Path, profile: AppProfile) -> None:
    profile.has_claude_md = (root / "CLAUDE.md").exists()
    if profile.has_claude_md:
        # Supplement compose detection with CLAUDE.md mentions
        text = _read_text(root / "CLAUDE.md").lower()
        if not profile.uses_keycloak and "keycloak" in text:
            profile.uses_keycloak = True
        if not profile.uses_kong and "kong" in text:
            profile.uses_kong = True
        if not profile.uses_hermes and "hermes" in text:
            profile.uses_hermes = True


def _classify_type(profile: AppProfile) -> None:
    platform_signals = [profile.uses_keycloak, profile.uses_kong, profile.uses_hermes]
    external_net_count = len(profile.networks)

    if sum(platform_signals) >= 2 or (sum(platform_signals) >= 1 and external_net_count >= 2):
        profile.type = "platform-service"
    elif external_net_count >= 1 or sum(platform_signals) == 1:
        profile.type = "microservice"
    else:
        profile.type = "standalone"


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return ""


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return {}
