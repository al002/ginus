from datetime import datetime
from unittest.mock import AsyncMock, Mock
from uuid import UUID

import pytest
from langchain_core.messages import AIMessage

from ginus.api.app import create_app
from ginus.api.schemas import TaskInput
from ginus.configuration import ConfigStore
from ginus.persistence.app_db.providers import ProviderRepository
from ginus.persistence.app_db.tasks import TaskRepository
from ginus.services.tasks import TaskService


@pytest.fixture
async def task_runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("GINUS_API_TOKEN", "test-sidecar-token")
    monkeypatch.setenv("GINUS_CONFIG_FILE", str(tmp_path / "config.json"))
    app = create_app(tmp_path, 18765)
    async with app.router.lifespan_context(app):
        state = app.state
        config = ConfigStore(state.config_path)
        config.set_workspace_root(str(tmp_path / "first"))
        provider = ProviderRepository(state.app_db_path).create(
            {
                "name": "test",
                "base_url": "https://example.com",
                "enabled": True,
                "models": [{"name": "one"}, {"name": "two"}],
            }
        )
        values = TaskInput(
            name="test",
            prompt="report",
            provider_id=UUID(provider["provider_id"]),
            model="one",
            agent_type="agent",
            frequency="daily",
            weekday=None,
            local_time="09:00",
            timezone="Asia/Shanghai",
            enabled=False,
        )
        agent = state.agent_service
        model = Mock(spec=["ainvoke", "bind_tools"])
        model.bind_tools.return_value = model
        model.ainvoke = AsyncMock(return_value=AIMessage(content="done"))
        monkeypatch.setattr(agent.executor.factory, "_model", lambda **kwargs: model)
        monkeypatch.setattr(agent.executor.factory, "_api_key", lambda provider: None)
        repo = TaskRepository(
            state.app_db_path, clock=lambda: datetime.fromisoformat("2026-12-15T00:00Z")
        )
        service = TaskService(repo, state.session_service, agent, wake=Mock())
        task = await service.create(values)
        yield service, UUID(task["task_id"]), values, model, config
