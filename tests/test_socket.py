import pytest
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator

from core.asgi import application


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_socket(client, django_user_model):
    origin = (b"origin", b"http://localhost:5173")
    anonymous = WebsocketCommunicator(application, "/ws/state", headers=[origin])
    assert not (await anonymous.connect())[0]
    await anonymous.disconnect()
    user = await django_user_model.objects.acreate(username="test")
    await client.aforce_login(user)
    cookie = (b"cookie", client.cookies.output(header="", sep=";").strip().encode())
    for value in (True, False):
        ws = WebsocketCommunicator(application, "/ws/state", headers=[origin, cookie])
        assert (await ws.connect())[0]
        result = await sync_to_async(client.post)(
            "/api/halt", {"halted": value}, content_type="application/json"
        )
        assert result.status_code == 200
        assert await ws.receive_from(timeout=3) == "refresh"
        await ws.disconnect()
