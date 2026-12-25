"""The OpenAI-style endpoint the agents talk to."""

import hmac
import logging
import re
import secrets
import traceback
from collections.abc import Iterable, Iterator, Sequence
from contextlib import closing
from pathlib import Path
from typing import Annotated, Final, Optional

import httpx
from fastapi import APIRouter, Header, Response
from fastapi.responses import JSONResponse, StreamingResponse

from src.chat.reply import ChoiceStream, Completion, restore_choice
from src.chat.request import Outgoing, as_it_is, prepare
from src.redaction.shorten import Shortener
from src.redaction.conceal import Body, Detector

DATA: Final = "data:"
DONE: Final = "[DONE]"


def _note(error: Exception) -> None:
    """Log what broke and where. Reason: an error's own message can hold chat text."""
    places = [
        f"{Path(frame.filename).name}:{frame.lineno}"
        for frame in traceback.extract_tb(error.__traceback__)[-4:]
    ]
    logging.error(f"{type(error).__name__} at {' > '.join(places)}")


def _events(lines: Iterable[str], outgoing: Outgoing) -> Iterator[str]:
    """The provider's stream with real values in it."""
    streams: dict[int, ChoiceStream] = {}
    for line in lines:
        data = line.removeprefix(DATA).strip()
        if not line.startswith(DATA) or not data:
            continue
        if data == DONE:
            yield f"{DATA} {DONE}\n\n"
            continue
        chunk = Completion.model_validate_json(data)
        # Reason: a chunk goes out even when it's empty, or the agent thinks we hang
        rows = [
            streams.setdefault(choice.index, ChoiceStream(outgoing)).feed(choice)
            for choice in chunk.choices
        ]
        for step in range(max(map(len, rows), default=1)):
            chunk.choices = [row[step] for row in rows if step < len(row)]
            yield f"{DATA} {chunk.model_dump_json(exclude_unset=True)}\n\n"


class ChatController:
    """Hides, sends, and puts back, unless the model is in the home. Nothing about a chat is stored."""

    def __init__(
        self,
        provider: Optional[httpx.Client],
        model: str,
        detectors: Sequence[Detector],
        shorten: Shortener,
        in_home: bool = False,
    ) -> None:
        """Set up the routes.

        Args:
            provider: Has the provider's base URL and key. None while there's no key
            model: The provider's name for the model
            detectors: Each finds the spans to hide in a text
            shorten: Leaves out the end of a very long message
            in_home: The model runs in the home, so nothing has to be hidden from it

        """
        self._provider = provider
        self._model = model
        self._detectors = detectors
        self._shorten = shorten
        self._in_home = in_home
        # Reason: a restart gives new made-up names, and every request brings the whole chat anyway
        self._secret = secrets.token_bytes(32)
        self.router = APIRouter()
        self.router.add_api_route("/v1/chat/completions", self.chat, methods=["POST"])
        self.router.add_api_route("/healthz", self.healthz, methods=["GET"])

    def healthz(self) -> dict[str, str]:
        """Answer once the name model is loaded."""
        return {"status": "ok"}

    def _seed(self, session_id: Optional[str]) -> bytes:
        """One per chat, so a provider can't link chats by a made-up name."""
        if session_id is None:
            return secrets.token_bytes(32)
        # Reason: OpenClaw sends "chat-a:0", and the number may change within a chat
        chat = re.sub(r":\d+$", "", session_id)
        return hmac.digest(self._secret, chat.encode(), "sha256")

    # Reason: not async, so FastAPI runs it in a thread; finding names keeps the processor busy
    def chat(
        self,
        body: Body,
        session_id: Annotated[Optional[str], Header(convert_underscores=False)] = None,
    ) -> Response:
        """Answer one chat completions request."""
        if self._provider is None:
            return JSONResponse({"error": {"message": "no provider key yet"}}, 503)
        try:
            return self._answer(self._provider, body, session_id)
        except httpx.HTTPError as error:
            _note(error)
            return JSONResponse({"error": {"message": "can't reach the model"}}, 502)
        except Exception as error:
            _note(error)
            return JSONResponse({"error": {"message": "the redactor failed"}}, 500)

    def _answer(
        self, provider: httpx.Client, body: Body, session_id: Optional[str]
    ) -> Response:
        outgoing = None
        if not self._in_home:
            seed = self._seed(session_id)
            outgoing = prepare(body, self._model, self._detectors, self._shorten, seed)
        sent = outgoing.body if outgoing else as_it_is(body, self._model)
        request = provider.build_request("POST", "chat/completions", json=sent)
        answer = provider.send(request, stream=True)
        if answer.is_error:
            answer.read()
            answer.close()
            logging.warning(f"provider said {answer.status_code}")
            return Response(
                answer.content, answer.status_code, media_type="application/json"
            )
        if body.get("stream") is True:
            return StreamingResponse(
                self._stream(answer, outgoing), media_type="text/event-stream"
            )
        answer.read()
        answer.close()
        if outgoing is None:
            return Response(answer.content, media_type="application/json")
        reply = Completion.model_validate_json(answer.content)
        reply.choices = [restore_choice(choice, outgoing) for choice in reply.choices]
        return Response(
            reply.model_dump_json(exclude_unset=True), media_type="application/json"
        )

    def _stream(
        self, answer: httpx.Response, outgoing: Optional[Outgoing]
    ) -> Iterator[str | bytes]:
        try:
            with closing(answer):
                if outgoing is None:
                    yield from answer.iter_bytes()
                else:
                    yield from _events(answer.iter_lines(), outgoing)
        except Exception as error:
            _note(error)
            yield f'{DATA} {{"error": {{"message": "the reply broke off"}}}}\n\n'
