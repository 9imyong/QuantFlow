from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction


def refresh(account):
    def publish():
        async_to_sync(get_channel_layer().group_send)(
            f"user.{account.user_id}", {"type": "refresh"}
        )

    transaction.on_commit(publish, robust=True)
