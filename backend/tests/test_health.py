import httpx
import pytest

from app.db.session import get_db
from app.main import app


@pytest.mark.asyncio
async def test_health_and_ready_endpoints(client: httpx.AsyncClient) -> None:
    health_res = await client.get("/health")
    assert health_res.status_code == 200
    assert health_res.json() == {"status": "ok"}

    ready_res = await client.get("/ready")
    assert ready_res.status_code == 200
    assert ready_res.json() == {"status": "ready", "database": "ok"}


@pytest.mark.asyncio
async def test_ready_returns_503_when_db_unavailable() -> None:
    class BrokenSession:
        async def execute(self, *_args, **_kwargs):
            raise RuntimeError("connection refused: postgres://secret@host")

    async def broken_db():
        yield BrokenSession()

    app.dependency_overrides[get_db] = broken_db
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as async_client:
            res = await async_client.get("/ready")
    finally:
        app.dependency_overrides.clear()

    assert res.status_code == 503
    assert res.json() == {"status": "not_ready", "database": "unavailable"}
    assert "secret" not in res.text
