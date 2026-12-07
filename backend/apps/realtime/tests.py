"""Phase 4 Channels WebSocket tests."""
from asgiref.sync import sync_to_async
from channels.testing import WebsocketCommunicator
import pytest

from apps.accounts.models import User, UserRole
from apps.accounts.services import issue_tokens_for_user
from apps.catalog.models import Part, PartCategory
from apps.inventory.models import StockMovementReason
from apps.inventory.services import adjust_part_stock
from config.asgi import application


@pytest.mark.asyncio
@pytest.mark.django_db(transaction=True)
async def test_websocket_jwt_auth_and_stock_broadcast() -> None:
    user = await sync_to_async(User.objects.create_user)(
        phone="+919900001111",
        password="StrongPassword#123",
        name="WS Shopkeeper",
        role=UserRole.SHOPKEEPER,
    )
    tokens = await sync_to_async(issue_tokens_for_user)(user)

    # Unauthenticated connection is rejected
    anon_comm = WebsocketCommunicator(application, "/ws/updates/")
    connected, close_code = await anon_comm.connect()
    assert not connected or close_code == 4001

    # Authenticated connection succeeds
    comm = WebsocketCommunicator(application, f"/ws/updates/?token={tokens['access']}")
    connected, _ = await comm.connect()
    assert connected

    ready_msg = await comm.receive_json_from()
    assert ready_msg["type"] == "connection.ready"
    assert ready_msg["data"]["role"] == UserRole.SHOPKEEPER

    # Create category + part and adjust stock -> triggers stock.updated event
    cat = await sync_to_async(PartCategory.objects.create)(name="WS Brakes")
    part = await sync_to_async(Part.objects.create)(
        category=cat,
        name="WS Disc Pad",
        sku="WS-SKU-001",
        price="500.00",
        mrp="600.00",
        stock=10,
        low_stock_threshold=3,
    )
    await sync_to_async(adjust_part_stock)(
        part_id=part.id,
        qty_change=-2,
        reason=StockMovementReason.ADJUSTMENT,
        actor=user,
    )

    event = await comm.receive_json_from()
    assert event["type"] == "stock.updated"
    assert event["data"]["part_id"] == part.id
    assert event["data"]["stock"] == 8

    # Ping/pong check
    await comm.send_json_to({"action": "ping"})
    pong = await comm.receive_json_from()
    assert pong["type"] == "heartbeat.pong"

    await comm.disconnect()
