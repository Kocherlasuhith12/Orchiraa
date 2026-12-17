from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.providers.base import Generation, ModelProvider
from app.services.execution import ExecutionService


@pytest.mark.anyio
async def test_service_accepts_provider_contract_without_ollama():
    provider = AsyncMock(spec=ModelProvider)
    provider.generate.return_value = Generation(text="fixture output", model="alternate")
    execution_id = uuid4()
    run = await ExecutionService(provider).run("test objective", execution_id)
    provider.generate.assert_awaited_once_with("test objective")
    provider.has_model.assert_not_called()
    assert (run.execution_id, run.model, run.output) == (execution_id, "alternate", "fixture output")
