"""Assemble all non-serializable dependencies for one agent run."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from contextlib import asynccontextmanager

import httpx
from langchain_ollama import ChatOllama
from langchain_openai import ChatOpenAI

from ginus.agent.prompts import PROMPT_VERSION, system_prompt_for
from ginus.agent.runtime import RunContext
from ginus.credentials import CredentialStore
from ginus.persistence.app_db.providers import ProviderRepository
from ginus.persistence.app_db.sessions import SessionRepository
from ginus.policy import PolicyEngine
from ginus.tools.dispatcher import ToolDispatcher
from ginus.tools.errors import ToolError
from ginus.tools.files import RootHandle
from ginus.tools.registry import registry_for, tool_schemas

TOOL_SCHEMA_VERSION = 4
POLICY_VERSION = 3

MODEL_CLASSES = {
    "openai": ChatOpenAI,
    "ollama": ChatOllama,
}


class RunAssemblyError(Exception):
    def __init__(self, code: str, *, retryable: bool = False):
        self.code = code
        self.retryable = retryable
        super().__init__(code)


class RunFactory:
    def __init__(self, *, database_path, credentials_path, config_path, limits, policy=None):
        self.providers = ProviderRepository(database_path)
        self.credentials = CredentialStore(credentials_path)
        self.sessions = SessionRepository(database_path)
        self.config_path = config_path
        self.limits = limits
        self.policy = policy or PolicyEngine.default(version=str(POLICY_VERSION))

    @asynccontextmanager
    async def run(self, *, session, workspace, run, cancel, emitter):
        provider = self._provider(session)
        api_key = self._api_key(provider)
        try:
            roots = await asyncio.to_thread(self._roots, session, workspace)
        except (KeyError, OSError, ValueError, ToolError) as error:
            raise RunAssemblyError("workspace_unavailable", retryable=True) from error

        system_prompt = system_prompt_for(session["agent_type"])
        fingerprint = compute_fingerprint(
            provider=provider,
            model=session["model"],
            prompt=system_prompt,
            roots=roots,
        )

        registry = registry_for(session["agent_type"])
        model = self._model(
            provider=provider,
            model_name=session["model"],
            api_key=api_key,
        ).bind_tools(tool_schemas(registry))
        http = httpx.AsyncClient(
            follow_redirects=False,
            trust_env=False,
            timeout=self.limits.fetch_timeout_s,
            headers={"User-Agent": "ginus/0.1"},
        )
        dispatcher = ToolDispatcher(
            registry=registry,
            roots=roots,
            http=http,
            limits=self.limits,
            cancel=cancel,
            credentials=self.credentials,
            policy=self.policy,
        )
        try:
            yield RunContext(
                model=model,
                dispatcher=dispatcher,
                emitter=emitter,
                cancel=cancel,
                deadline=time.monotonic() + self.limits.max_active_ms / 1000,
                limits=self.limits,
                fingerprint=fingerprint,
                roots=roots,
                system_prompt=system_prompt,
            )
        finally:
            await http.aclose()

    def _provider(self, session: dict) -> dict:
        provider = self.providers.get(session["provider_id"])
        if provider is None:
            raise RunAssemblyError("provider_not_found")
        if not provider["enabled"]:
            raise RunAssemblyError("provider_disabled")
        models = provider.get("models", [])
        if isinstance(models, str):
            try:
                models = json.loads(models)
            except json.JSONDecodeError as error:
                raise RunAssemblyError("model_disabled") from error
        selected = next(
            (model for model in models if model.get("name") == session["model"]),
            None,
        )
        if selected is None or not selected.get("enabled", True):
            raise RunAssemblyError("model_disabled")
        return provider

    def _model(self, *, provider: dict, model_name: str, api_key: str | None):
        provider_name = normalize_provider_name(provider["name"])
        model_class = model_class_for(provider_name)

        common = {
            "model": model_name,
            "base_url": provider["base_url"],
            "timeout": self.limits.model_timeout_s,
        }
        if provider_name == "openai":
            common.update({"api_key": api_key or "not-required", "max_retries": 0})
        return model_class(**common)

    def _api_key(self, provider: dict) -> str | None:
        with self.credentials.locked():
            return self.credentials.read().get("providers", {}).get(provider["name"])

    def _roots(self, session: dict, workspace: dict) -> dict[str, RootHandle]:
        workspace_root = RootHandle.from_workspace(workspace)
        workspace_root.verify()
        roots = {"workspace": workspace_root}
        entries = session.get("extra_roots", [])
        if isinstance(entries, str):
            entries = json.loads(entries)
        for entry in entries:
            if entry.get("state") == "unavailable":
                continue
            root_id = str(entry["root_id"])
            path = entry["root_path"] if "root_path" in entry else entry["path"]
            handle = RootHandle.open(root_id, path)
            if root_id in roots or entry.get("root_identity", handle.identity) != handle.identity:
                raise ToolError("root_identity_changed")
            roots[handle.root_id] = handle
        return roots


def compute_fingerprint(*, provider, model, prompt, roots) -> str:
    payload = {
        "endpoint": provider["base_url"],
        "model": model,
        "prompt_version": PROMPT_VERSION,
        "prompt": prompt,
        "tool_schema_version": TOOL_SCHEMA_VERSION,
        "policy_version": POLICY_VERSION,
        "roots": sorted(
            (
                handle.root_id,
                str(handle.path),
                handle.identity,
            )
            for handle in roots.values()
        ),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def normalize_provider_name(name: str) -> str:
    return name.strip().casefold()


def model_class_for(provider_name: str):
    normalized = normalize_provider_name(provider_name)
    try:
        return MODEL_CLASSES[normalized]
    except KeyError as error:
        raise RunAssemblyError("provider_unsupported") from error
