from vatek_api.base import publish


async def publish_media_uploaded(
    media_url: str, media_id: str, content_type: str, user_id: str
) -> None:
    await publish(
        exchange_name="ai_video_generation",
        queue_name="ai_video_generation_result",
        body={
            "media_url": media_url,
            "media_id": media_id,
            "content_type": content_type,
            "user_id": user_id,
        },
    )
