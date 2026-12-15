"""Typed HTTP dependencies backed by the current sidecar instance."""

from typing import Annotated

from fastapi import Depends, Request

from ginus.configuration import ConfigStore
from ginus.credentials import CredentialStore
from ginus.persistence.app_db.providers import ProviderRepository
from ginus.persistence.app_db.sessions import SessionRepository
from ginus.services.agent import AgentService
from ginus.services.providers import ProviderService
from ginus.services.tasks import TaskService


def get_agent_service(request: Request) -> AgentService:
    return request.app.state.agent_service


def get_task_service(request: Request) -> TaskService:
    return request.app.state.task_service


def get_sessions(request: Request) -> SessionRepository:
    return SessionRepository(request.app.state.app_db_path)


def get_config_store(request: Request) -> ConfigStore:
    return ConfigStore(request.app.state.config_path)


def get_credentials(request: Request) -> CredentialStore:
    return CredentialStore(request.app.state.credentials_path)


CredentialsDep = Annotated[CredentialStore, Depends(get_credentials)]


def get_provider_service(
    request: Request, credentials: CredentialsDep
) -> ProviderService:
    return ProviderService(
        ProviderRepository(request.app.state.app_db_path), credentials
    )


ProviderServiceDep = Annotated[ProviderService, Depends(get_provider_service)]
AgentServiceDep = Annotated[AgentService, Depends(get_agent_service)]
TaskServiceDep = Annotated[TaskService, Depends(get_task_service)]
SessionsDep = Annotated[SessionRepository, Depends(get_sessions)]
ConfigDep = Annotated[ConfigStore, Depends(get_config_store)]
