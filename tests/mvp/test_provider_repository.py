import json
import sqlite3
from pathlib import Path

import pytest

from ginus.persistence.app_db.providers import ProviderConflict, ProviderRepository


@pytest.fixture
def repository(tmp_path):
    database = tmp_path / "app.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.executescript(
            Path("ginus/persistence/app_db/001_initial.sql").read_text()
        )
    return ProviderRepository(database)


def test_model_list_persistence(repository):
    models = [
        {"name": "first", "enabled": True},
        {"name": "second", "enabled": False},
    ]
    provider = repository.create(
        {
            "name": "test",
            "base_url": "https://example.com",
            "models": models,
            "enabled": True,
        }
    )
    provider_id = provider["provider_id"]
    assert provider["models"] == models
    with sqlite3.connect(repository.database_path) as connection:
        stored = connection.execute("SELECT models FROM providers").fetchone()[0]
    assert json.loads(stored) == models

    restarted = ProviderRepository(repository.database_path)
    assert restarted.get(provider_id) == provider
    assert restarted.get_by_name("test") == provider
    assert restarted.list() == [provider]

    updated = restarted.update(provider_id, {"models": [models[1]]})
    assert updated["models"] == [models[1]]
    assert restarted.get(provider_id) == updated
    assert restarted.update(provider_id, {"enabled": False})["models"] == [models[1]]
    assert restarted.prepare_delete(provider_id)["models"] == [models[1]]
    assert restarted.delete(provider_id) is True


def test_default_models_and_conflict_rollback(repository):
    values = {"name": "test", "base_url": "https://example.com", "enabled": True}
    first = repository.create(values)
    assert first["models"] == []
    second = repository.create({**values, "name": "other"})

    with pytest.raises(ProviderConflict):
        repository.update(
            second["provider_id"],
            {"name": "test", "models": [{"name": "new", "enabled": False}]},
        )
    assert repository.get(second["provider_id"]) == second


@pytest.mark.parametrize("models", [None, "null", '"model"', "{}", "invalid"])
def test_database_rejects_non_array_models(repository, models):
    provider = repository.create(
        {"name": "test", "base_url": "https://example.com", "enabled": True}
    )
    with sqlite3.connect(repository.database_path) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("UPDATE providers SET models = ?", (models,))
    assert repository.get(provider["provider_id"]) == provider
