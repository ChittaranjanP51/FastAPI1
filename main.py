"""
7 simple FastAPI use cases, in one runnable file.

    pip install "fastapi[standard]"      # FastAPI >= 0.135 (built-in SSE)
    export API_KEY=change-me             # Windows (cmd): set API_KEY=change-me
    fastapi dev main.py                  # then open http://127.0.0.1:8000/docs

The model / LLM calls are stand-ins. Swap them for your real clients.
"""

import asyncio
import os
from contextlib import asynccontextmanager
from secrets import compare_digest

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, UploadFile
from fastapi.security import APIKeyHeader
from fastapi.sse import EventSourceResponse
from pydantic import BaseModel, Field


# --- Stand-ins: replace with your real model / LLM clients -------------------

def load_model():
    """Pretend-expensive model load (joblib, transformers, ...)."""
    return lambda text: "positive" if "love" in text.lower() else "negative"


def llm(text: str, max_words: int) -> str:
    return " ".join(text.split()[:max_words])


async def llm_stream(q: str):
    for word in f"You asked: {q}".split():
        await asyncio.sleep(0.05)
        yield word + " "


def route_with_llm(event: dict) -> None:
    print(f"triaged ticket {event.get('id')}")


# --- 3. Load the model once, at startup ---------------------------------------

ml = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    ml["clf"] = load_model()  # runs once
    yield
    ml.clear()


app = FastAPI(title="7 simple FastAPI use cases", lifespan=lifespan)


# --- 7. API-key guard (applied to /summarize below) ---------------------------

API_KEY = os.environ["API_KEY"]  # fail fast at boot if it's missing
header = APIKeyHeader(name="X-API-Key")


def require_key(key: str = Depends(header)):
    if not compare_digest(key, API_KEY):  # timing-safe, unlike ==
        raise HTTPException(401, "Invalid API key")


# --- 1. Health check (+ free interactive docs at /docs) -----------------------

@app.get("/health")
def health():
    return {"status": "ok"}


# --- 2. Validate input before it reaches the model ----------------------------

class SummarizeIn(BaseModel):
    text: str = Field(min_length=50)
    max_words: int = Field(100, ge=10, le=300)


@app.post("/summarize", dependencies=[Depends(require_key)])
def summarize(req: SummarizeIn):
    out = llm(req.text, req.max_words)
    return {"summary": out}


# --- 3. (cont.) Predict with the model loaded at startup ----------------------

class Review(BaseModel):
    text: str


@app.post("/predict")
def predict(review: Review):
    return {"label": ml["clf"](review.text)}


# --- 4. Stream tokens with built-in Server-Sent Events -------------------------

@app.get("/chat", response_class=EventSourceResponse)
async def chat(q: str):
    async for token in llm_stream(q):
        yield {"token": token}


# --- 5. Accept a file for document AI -----------------------------------------

@app.post("/extract")
async def extract(file: UploadFile):
    data = await file.read()
    # hand `data` to your document-AI model
    return {
        "name": file.filename,
        "type": file.content_type,
        "kb": round(len(data) / 1024, 1),
    }


# --- 6. Webhook: reply fast, do the slow work after the response --------------

def triage(event: dict):
    route_with_llm(event)  # the slow part


@app.post("/hooks/ticket", status_code=202)
def hook(event: dict, bg: BackgroundTasks):
    bg.add_task(triage, event)
    return {"accepted": True}
