from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse
import uuid
import httpx
import json
import os
from dotenv import load_dotenv
from pydantic import BaseModel

load_dotenv()

BE_BASE_URL = os.getenv("BE_BASE_URL")
BE_INTERNAL_KEY = os.getenv("BE_INTERNAL_KEY")
API_KEY = os.getenv("API_KEY")

web_app = FastAPI()


job_store = {}


class NewObject(BaseModel):
    image: str
    prompt: str
    position: list[float]


class PreservedObject(BaseModel):
    position: list[float]


class GenerateRequest(BaseModel):
    user_id: str
    media_id: int
    media_url: str
    prompt: str
    new_objects: dict[str, NewObject]
    preserved_objects: dict[str, PreservedObject]
    destinations: list[list[float]] = []


async def upload_to_be(video_bytes: bytes, media_id: int) -> str:
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"{BE_BASE_URL}/api/v1/media/videos",
            headers={"x-internal-key": BE_INTERNAL_KEY},
            files={"file": (f"{media_id}.mp4", video_bytes, "video/mp4")},
            timeout=60,
        )
        resp.raise_for_status()
        data = resp.json()
        return data["media_url"]


async def notify_rabbitmq(media_url: str, media_id: int, user_id: str):
    from Push_mess import publish_media_uploaded

    await publish_media_uploaded(
        media_url=media_url,
        media_id=media_id,
        content_type="video/mp4",
        user_id=user_id,
    )


@web_app.post("/preprocess-and-generate")
async def preprocess_and_generate(
    request: GenerateRequest,
    x_api_key: str = Header(...),
):
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Unauthorized")

    import modal

    WanVideoWorker = modal.Cls.from_name("vatek_genvideo", "WanVideoWorker")
    worker = WanVideoWorker()

    job_id = str(uuid.uuid4())

    pre_call = worker.preprocess.spawn(
        video_bytes=request.media_url,
        bboxes=[obj.position for obj in request.new_objects.values()],
        destinations=request.destinations,
        user_boxes=[obj.position for obj in request.preserved_objects.values()],
        positive_prompt=request.prompt,
    )

    gen_call = worker.run.spawn(
        job_id=job_id,
        preprocess_call_id=pre_call.object_id,
        positive_prompt=request.prompt,
    )

    job_store[gen_call.object_id] = {
        "user_id": request.user_id,
        "media_id": request.media_id,
        "job_id": job_id,
    }

    return {
        "job_id": job_id,
        "preprocess_call_id": pre_call.object_id,
        "generate_call_id": gen_call.object_id,
    }


@web_app.get("/status/{function_call_id}")
async def status(
    function_call_id: str,
    x_api_key: str = Header(...),
):
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Unauthorized")

    import modal
    from modal.functions import FunctionCall

    try:
        call = FunctionCall.from_id(function_call_id)
        result = call.get(timeout=0)

        meta = job_store.get(function_call_id, {})
        user_id = meta.get("user_id", "")
        media_id = meta.get("media_id", 0)

        media_url = await upload_to_be(result, media_id)
        await notify_rabbitmq(media_url, media_id, user_id)

        return {"status": "done", "media_url": media_url}

    except TimeoutError:
        return {"status": "running"}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


@web_app.get("/health")
async def health():
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(web_app, host="0.0.0.0", port=8000)
