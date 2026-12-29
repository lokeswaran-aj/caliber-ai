"""Sarvam Bulbul v4 Pro spoken coaching debrief script sanitizer and TTS synthesizer."""

from __future__ import annotations

import base64
import io
import logging
import re
import wave
from dataclasses import dataclass
from uuid import UUID, uuid4

import httpx

from caliber_api.services.errors import (
    NonRetryableExtractionError,
    TransientExtractionError,
)
from caliber_shared.schemas import InterviewReportData, ReportVerdict

logger = logging.getLogger("caliber_api.services.debrief_tts")

SARVAM_TTS_REST_URL = "https://api.sarvam.ai/text-to-speech"
DEFAULT_DEBRIEF_MODEL = "bulbul:v4-pro"
DEFAULT_DEBRIEF_SPEAKER = "sanchita_en_social"
DEFAULT_DEBRIEF_LANGUAGE = "en-IN"
DEFAULT_DEBRIEF_SAMPLE_RATE = 24000
DEFAULT_DEBRIEF_PACE = 1.05
DEFAULT_DEBRIEF_PAUSE_SEC = 0.30
MAX_DEBRIEF_SEGMENTS = 3
MAX_LLM_COACHING_SEGMENTS = 2
MIN_LLM_COACHING_SEGMENTS = 2
MAX_DEBRIEF_SEGMENT_CHARS = 480  # Hard Sarvam v4-pro API cap is 500 chars including tags.

# Restrict debrief prosody strictly to the three calm coaching tags we prompt.
_ALLOWED_EMOTION_TAGS = frozenset({"happy", "confused"})
_ALLOWED_SOUND_TAGS = frozenset({"SIGH"})

_GENERIC_TYPE_RE = re.compile(r"(?<=[A-Za-z0-9_])<([A-Za-z0-9_,\s]{1,40})>")
_ANGLE_TAG_RE = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9_\-:]*)(?:\s[^>]*)?(/?)\s*>")
_BRACKET_TAG_RE = re.compile(r"\[([^\]]+)\]")
_MD_HEADING_RE = re.compile(r"(?m)^\s*#{1,6}\s+")
_MD_BOLD_ITALIC_RE = re.compile(r"\*{1,3}([^*]+)\*{1,3}")
_MD_DOUBLE_UNDER_RE = re.compile(r"__([^_]+)__")
_MD_CODE_RE = re.compile(r"`+([^`]*)`+")
_TRAILING_PARTIAL_TAG_RE = re.compile(r"</?[A-Za-z][^>]*$")
_TRAILING_PARTIAL_BRACKET_RE = re.compile(r"\[[^\]]*$")
_WHITESPACE_RE = re.compile(r"\s+")

_GENERIC_DEBRIEF_ERROR_MESSAGE = (
    "Could not generate the spoken coaching debrief right now. Please try again later."
)
_TEMPORARY_DEBRIEF_ERROR_MESSAGE = (
    "Spoken coaching debrief service is temporarily busy. Please try again shortly."
)

_VERDICT_SPOKEN_LABELS: dict[ReportVerdict, str] = {
    "strong_hire": "Strong Hire",
    "hire": "Hire",
    "lean_hire": "Lean Hire",
    "lean_no_hire": "Lean No Hire",
    "no_hire": "No Hire",
}

_ONES = (
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
)
_TENS = (
    "",
    "",
    "twenty",
    "thirty",
    "forty",
    "fifty",
    "sixty",
    "seventy",
    "eighty",
    "ninety",
)


class DebriefScriptRejectedError(NonRetryableExtractionError):
    """Raised when Sarvam returns HTTP 400 rejecting a debrief script segment."""


@dataclass(frozen=True, slots=True)
class SynthesizedDebrief:
    """Joined WAV audio bytes and metadata produced by ``DebriefSynthesizer``."""

    audio_bytes: bytes
    content_type: str
    duration_sec: float
    segment_count: int
    speaker: str
    model: str


def build_debrief_gcs_key(
    user_id: str,
    interview_id: UUID,
    *,
    claim_id: str | None = None,
) -> str:
    """Return a unique-per-claim private GCS object key for an interview's spoken debrief."""
    token = (claim_id or uuid4().hex[:12]).strip()
    return f"debriefs/{user_id}/{interview_id}/debrief-{token}.wav"


def _score_to_words(score: int) -> str:
    clamped = max(0, min(100, int(score)))
    if clamped < 20:
        return _ONES[clamped]
    if clamped == 100:
        return "one hundred"
    tens, ones = divmod(clamped, 10)
    if ones == 0:
        return _TENS[tens]
    return f"{_TENS[tens]}-{_ONES[ones]}"


def _replace_angle_tag(match: re.Match[str]) -> str:
    slash = match.group(1)
    name = match.group(2).strip().lower()
    self_closing = match.group(3)
    if self_closing:
        return " "
    if name in _ALLOWED_EMOTION_TAGS:
        return f"<{slash}{name}>"
    return " "


def _replace_bracket_tag(match: re.Match[str]) -> str:
    token = match.group(1).strip().upper()
    if token in _ALLOWED_SOUND_TAGS:
        return f"[{token}]"
    return " "


def _strip_all_tags(text: str) -> str:
    no_angles = _ANGLE_TAG_RE.sub(" ", text)
    no_brackets = _BRACKET_TAG_RE.sub(" ", no_angles)
    return _WHITESPACE_RE.sub(" ", no_brackets).strip()


def _balance_emotion_tags(text: str, max_chars: int) -> str:
    """Drop stray closing tags and close any open allowed emotion tags within ``max_chars``."""
    open_stack: list[str] = []
    out_parts: list[str] = []
    last_idx = 0

    for match in _ANGLE_TAG_RE.finditer(text):
        out_parts.append(text[last_idx : match.start()])
        slash = match.group(1)
        name = match.group(2).strip().lower()
        last_idx = match.end()
        if name not in _ALLOWED_EMOTION_TAGS:
            continue
        if slash:
            if name in open_stack:
                open_stack.remove(name)
                out_parts.append(f"</{name}>")
        else:
            open_stack.append(name)
            out_parts.append(f"<{name}>")

    out_parts.append(text[last_idx:])
    balanced = "".join(out_parts).strip()

    for tag in reversed(open_stack):
        closing = f"</{tag}>"
        if len(balanced) + len(closing) <= max_chars:
            balanced = f"{balanced}{closing}"
        else:
            # Remove the unclosable opener rather than emitting an unclosed tag.
            balanced = balanced.replace(f"<{tag}>", "", 1).strip()

    return balanced


def _truncate_safely(text: str, max_chars: int) -> str:
    """Truncate text to <= ``max_chars`` without splitting inside an emotion/sound tag."""
    if len(text) <= max_chars:
        return _balance_emotion_tags(text, max_chars)

    # Reserve room for closing emotion tags that may remain open after truncation.
    budget = max(40, max_chars - 24)
    candidate = text[:budget]

    # Strip only genuine incomplete tag fragments at the tail (preserve literal '<' like 'x < 5').
    candidate = _TRAILING_PARTIAL_TAG_RE.sub("", candidate)
    candidate = _TRAILING_PARTIAL_BRACKET_RE.sub("", candidate)

    # Prefer ending on a sentence boundary or word boundary.
    sentence_cut = max(candidate.rfind(". "), candidate.rfind("! "), candidate.rfind("? "))
    if sentence_cut >= int(budget * 0.55):
        candidate = candidate[: sentence_cut + 1]
    else:
        word_cut = candidate.rfind(" ")
        if word_cut >= int(budget * 0.6):
            candidate = candidate[:word_cut]
        candidate = candidate.rstrip(",;:- ")
        if candidate and candidate[-1] not in ".!?":
            candidate = f"{candidate}."

    return _balance_emotion_tags(candidate.strip(), max_chars)


def _clean_markdown(text: str) -> str:
    """Strip Markdown wrappers without mangling identifiers like ``user_id`` or ``C#``."""
    cleaned = _MD_HEADING_RE.sub("", text)
    cleaned = _MD_CODE_RE.sub(r"\1", cleaned)
    cleaned = _MD_BOLD_ITALIC_RE.sub(r"\1", cleaned)
    cleaned = _MD_DOUBLE_UNDER_RE.sub(r"\1", cleaned)
    # Turn code generics like List<String> into spoken phrasing before stripping HTML tags.
    cleaned = _GENERIC_TYPE_RE.sub(r" of \1", cleaned)
    return cleaned


def sanitize_debrief_segment(raw_text: str) -> str | None:
    """Clean one Bulbul v4 Pro segment, keeping only allowed coaching tags and <= 480 chars."""
    if not raw_text or not raw_text.strip():
        return None

    cleaned = _clean_markdown(raw_text)
    cleaned = _ANGLE_TAG_RE.sub(_replace_angle_tag, cleaned)
    cleaned = _BRACKET_TAG_RE.sub(_replace_bracket_tag, cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    cleaned = _truncate_safely(cleaned, MAX_DEBRIEF_SEGMENT_CHARS)

    # Sarvam returns HTTP 400 if a request contains only tags and no spoken words.
    spoken = _strip_all_tags(cleaned)
    if len(spoken) < 8 or not any(ch.isalpha() for ch in spoken):
        return None
    return cleaned


def normalize_debrief_segments(raw_segments: list[str]) -> list[str]:
    """Sanitize and bound an LLM-authored list of Bulbul v4 Pro coaching debrief segments."""
    cleaned: list[str] = []
    for item in raw_segments:
        seg = sanitize_debrief_segment(item)
        if seg is not None:
            cleaned.append(seg)
        if len(cleaned) >= MAX_LLM_COACHING_SEGMENTS:
            break
    return cleaned


def build_score_verdict_opener(
    report: InterviewReportData,
    *,
    role_title: str,
    company_name: str | None = None,
    round_number: int = 1,
) -> str:
    """Deterministically build the score & verdict opener so audio never contradicts the UI."""
    role_phrase = (
        f"that {company_name} {role_title} round" if company_name else f"that {role_title} round"
    )
    if round_number > 1:
        role_phrase = f"round {_score_to_words(round_number)} for {role_title}"

    score_words = _score_to_words(report.overall_score)
    verdict_label = _VERDICT_SPOKEN_LABELS.get(report.verdict, "evaluated")

    if report.overall_score >= 74:
        opener = (
            f"<happy>Hey! Great work finishing {role_phrase} — you scored {score_words} out of "
            f"a hundred, landing at {verdict_label}.</happy>"
        )
    elif report.overall_score >= 58:
        opener = (
            f"<happy>Hey! Solid job getting through {role_phrase} — you scored {score_words} out "
            f"of a hundred, right on the {verdict_label} line.</happy>"
        )
    else:
        opener = (
            f"Hey, thanks for pushing through {role_phrase}. You came in at {score_words} out of "
            f"a hundred, which puts this round at {verdict_label}."
        )

    sanitized = sanitize_debrief_segment(opener)
    assert sanitized is not None
    return sanitized


def build_fallback_debrief_segments(
    report: InterviewReportData,
    *,
    role_title: str,
    company_name: str | None = None,
    round_number: int = 1,
) -> list[str]:
    """Deterministically build 2-3 expressive Bulbul v4 Pro segments from structured report data."""
    opener = build_score_verdict_opener(
        report,
        role_title=role_title,
        company_name=company_name,
        round_number=round_number,
    )

    strength_line = ""
    if report.strengths:
        strength_line = f" One thing that stood out: {report.strengths[0].rstrip('.')}."
    elif report.executive_summary:
        first_sentence = report.executive_summary.split(".")[0].strip()
        if first_sentence:
            strength_line = f" {first_sentence}."

    seg_1 = sanitize_debrief_segment(f"{opener}{strength_line}") or opener

    weak_topics = sorted(
        (t for t in report.topics if t.covered),
        key=lambda t: (t.score, -t.stuck_count, -t.nudge_count),
    )
    gap_parts: list[str] = []
    if weak_topics and (weak_topics[0].score <= 3 or weak_topics[0].stuck_count > 0):
        weak = weak_topics[0]
        if weak.gaps:
            gap_parts.append(
                f"[SIGH] Where you lost momentum was on {weak.title}... "
                f"<confused>{weak.gaps[0].rstrip('.')}.</confused>"
            )
        else:
            gap_parts.append(
                f"[SIGH] The main area to tighten up is {weak.title}, "
                "where your explanation needed more concrete production trade-offs."
            )
    elif report.improvements:
        gap_parts.append(
            f"The main gap to close before your next round is this... "
            f"{report.improvements[0].rstrip('.')}."
        )

    seg_2 = sanitize_debrief_segment(" ".join(gap_parts)) if gap_parts else None

    if report.next_round_focus:
        focus = report.next_round_focus[0].rstrip(".")
        closing = (
            f"Here is your single highest-leverage fix for the retake: {focus}. "
            "<happy>Tighten that up on your next round, and your score will jump fast!</happy>"
        )
    else:
        closing = (
            "Before your next round, slow down for two seconds on hard follow-ups and walk "
            "through failure modes out loud. "
            "<happy>You have a strong foundation — come back for a retake and crush it!</happy>"
        )
    seg_3 = sanitize_debrief_segment(closing)

    return [seg for seg in (seg_1, seg_2, seg_3) if seg is not None][:MAX_DEBRIEF_SEGMENTS]


def resolve_debrief_segments(
    report: InterviewReportData,
    *,
    role_title: str,
    company_name: str | None = None,
    round_number: int = 1,
) -> list[str]:
    """Always ground Segment 1 to the verified score/verdict, pairing with LLM or fallback body."""
    coaching_segments = normalize_debrief_segments(list(report.debrief_segments))
    if len(coaching_segments) >= MIN_LLM_COACHING_SEGMENTS:
        opener = build_score_verdict_opener(
            report,
            role_title=role_title,
            company_name=company_name,
            round_number=round_number,
        )
        return [opener, *coaching_segments[:MAX_LLM_COACHING_SEGMENTS]][:MAX_DEBRIEF_SEGMENTS]

    return build_fallback_debrief_segments(
        report,
        role_title=role_title,
        company_name=company_name,
        round_number=round_number,
    )


def concatenate_wav_chunks(
    wav_chunks: list[bytes],
    *,
    pause_sec: float = DEFAULT_DEBRIEF_PAUSE_SEC,
) -> tuple[bytes, float]:
    """Concatenate mono/stereo PCM WAV buffers with a short silence gap and return duration."""
    if not wav_chunks:
        raise ValueError("At least one WAV audio chunk is required.")

    base_params: wave._wave_params | None = None
    pcm_parts: list[bytes] = []

    for idx, raw_wav in enumerate(wav_chunks):
        try:
            with wave.open(io.BytesIO(raw_wav), "rb") as reader:
                params = reader.getparams()
                frames = reader.readframes(params.nframes)
        except (wave.Error, EOFError) as exc:
            raise NonRetryableExtractionError(
                _GENERIC_DEBRIEF_ERROR_MESSAGE,
                detail=f"Sarvam Bulbul v4 Pro returned unreadable WAV audio: {exc}",
            ) from exc

        if base_params is None:
            base_params = params
        elif (
            params.nchannels != base_params.nchannels
            or params.sampwidth != base_params.sampwidth
            or params.framerate != base_params.framerate
        ):
            raise NonRetryableExtractionError(
                _GENERIC_DEBRIEF_ERROR_MESSAGE,
                detail="Sarvam Bulbul v4 Pro returned inconsistent WAV parameters across segments.",
            )

        pcm_parts.append(frames)
        if idx < len(wav_chunks) - 1 and pause_sec > 0:
            silence_frames = int(round(base_params.framerate * pause_sec))
            silence_bytes = silence_frames * base_params.sampwidth * base_params.nchannels
            pcm_parts.append(b"\x00" * silence_bytes)

    assert base_params is not None
    out_buf = io.BytesIO()
    with wave.open(out_buf, "wb") as writer:
        writer.setnchannels(base_params.nchannels)
        writer.setsampwidth(base_params.sampwidth)
        writer.setframerate(base_params.framerate)
        for part in pcm_parts:
            writer.writeframes(part)

    joined_bytes = out_buf.getvalue()
    frame_stride = max(1, base_params.nchannels * base_params.sampwidth)
    total_frames = sum(len(part) for part in pcm_parts) / frame_stride
    duration_sec = round(total_frames / max(1, base_params.framerate), 2)
    return joined_bytes, duration_sec


class DebriefSynthesizer:
    """Async REST client for Sarvam Bulbul v4 Pro multi-segment spoken debrief synthesis."""

    def __init__(
        self,
        *,
        api_key: str,
        model: str = DEFAULT_DEBRIEF_MODEL,
        speaker: str = DEFAULT_DEBRIEF_SPEAKER,
        target_language_code: str = DEFAULT_DEBRIEF_LANGUAGE,
        speech_sample_rate: int = DEFAULT_DEBRIEF_SAMPLE_RATE,
        pace: float = DEFAULT_DEBRIEF_PACE,
        timeout_sec: float = 90.0,
        endpoint_url: str = SARVAM_TTS_REST_URL,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.api_key = api_key.strip()
        self.model = model.strip() or DEFAULT_DEBRIEF_MODEL
        self.speaker = speaker.strip() or DEFAULT_DEBRIEF_SPEAKER
        self.target_language_code = target_language_code.strip() or DEFAULT_DEBRIEF_LANGUAGE
        self.speech_sample_rate = speech_sample_rate
        self.pace = pace
        self.timeout_sec = timeout_sec
        self.endpoint_url = endpoint_url.strip()
        self._http_client = http_client

    async def _synthesize_segment(
        self,
        client: httpx.AsyncClient,
        text: str,
        *,
        segment_index: int,
    ) -> bytes:
        payload = {
            "text": text,
            "target_language_code": self.target_language_code,
            "model": self.model,
            "speaker": self.speaker,
            "speech_sample_rate": self.speech_sample_rate,
            "output_audio_codec": "wav",
            "pace": self.pace,
        }
        headers = {
            "api-subscription-key": self.api_key,
            "Content-Type": "application/json",
            "User-Agent": "CaliberAI-Debrief/1.0",
        }

        try:
            response = await client.post(self.endpoint_url, json=payload, headers=headers)
        except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError) as exc:
            raise TransientExtractionError(
                _TEMPORARY_DEBRIEF_ERROR_MESSAGE,
                detail=f"Sarvam Bulbul v4 Pro network/timeout error: {exc}",
            ) from exc
        except httpx.HTTPError as exc:
            raise TransientExtractionError(
                _TEMPORARY_DEBRIEF_ERROR_MESSAGE,
                detail=f"Sarvam Bulbul v4 Pro HTTP client error: {exc}",
            ) from exc

        if response.status_code in {429, 500, 502, 503, 504}:
            snippet = response.text[:240].strip()
            raise TransientExtractionError(
                _TEMPORARY_DEBRIEF_ERROR_MESSAGE,
                detail=f"Sarvam Bulbul v4 Pro transient HTTP {response.status_code}: {snippet}",
            )
        if response.status_code == 400:
            snippet = response.text[:240].strip()
            raise DebriefScriptRejectedError(
                _GENERIC_DEBRIEF_ERROR_MESSAGE,
                detail=(
                    f"Sarvam Bulbul v4 Pro rejected segment {segment_index} (HTTP 400): {snippet}"
                ),
            )
        if response.status_code != 200:
            snippet = response.text[:240].strip()
            raise NonRetryableExtractionError(
                _GENERIC_DEBRIEF_ERROR_MESSAGE,
                detail=(
                    f"Sarvam Bulbul v4 Pro failed on segment {segment_index} "
                    f"(HTTP {response.status_code}): {snippet}"
                ),
            )

        try:
            body = response.json()
        except ValueError as exc:
            raise TransientExtractionError(
                _TEMPORARY_DEBRIEF_ERROR_MESSAGE,
                detail=f"Sarvam Bulbul v4 Pro returned invalid JSON: {exc}",
            ) from exc

        request_id = body.get("request_id")
        warnings = body.get("warnings")
        if warnings:
            logger.warning(
                "Bulbul v4 Pro segment %d returned warnings (request_id=%s): %s",
                segment_index,
                request_id,
                warnings,
            )
        else:
            logger.info(
                "Bulbul v4 Pro segment %d synthesized (request_id=%s, chars=%d).",
                segment_index,
                request_id,
                len(text),
            )

        audios = body.get("audios")
        if not isinstance(audios, list) or not audios or not isinstance(audios[0], str):
            raise TransientExtractionError(
                _TEMPORARY_DEBRIEF_ERROR_MESSAGE,
                detail=(
                    f"Sarvam Bulbul v4 Pro returned empty audio payload (request_id={request_id})"
                ),
            )

        try:
            return base64.b64decode(audios[0])
        except ValueError as exc:
            raise NonRetryableExtractionError(
                _GENERIC_DEBRIEF_ERROR_MESSAGE,
                detail=f"Sarvam Bulbul v4 Pro returned invalid base64 audio: {exc}",
            ) from exc

    async def synthesize_segments(self, segments: list[str]) -> SynthesizedDebrief:
        """Synthesize sanitized segments via Bulbul v4 Pro and join them into one WAV buffer."""
        if not self.api_key:
            raise NonRetryableExtractionError(
                _GENERIC_DEBRIEF_ERROR_MESSAGE,
                detail="SARVAM_API_KEY is not configured.",
            )

        sanitized = [
            seg for item in segments if (seg := sanitize_debrief_segment(item)) is not None
        ][:MAX_DEBRIEF_SEGMENTS]
        if not sanitized:
            raise NonRetryableExtractionError(
                _GENERIC_DEBRIEF_ERROR_MESSAGE,
                detail="No valid spoken debrief script segments were available to synthesize.",
            )

        owns_client = self._http_client is None
        client = self._http_client or httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout_sec, connect=15.0)
        )
        try:
            wav_chunks: list[bytes] = []
            for idx, segment in enumerate(sanitized, start=1):
                wav_chunks.append(
                    await self._synthesize_segment(client, segment, segment_index=idx)
                )
        finally:
            if owns_client:
                await client.aclose()

        joined_wav, duration_sec = concatenate_wav_chunks(wav_chunks)
        return SynthesizedDebrief(
            audio_bytes=joined_wav,
            content_type="audio/wav",
            duration_sec=duration_sec,
            segment_count=len(sanitized),
            speaker=self.speaker,
            model=self.model,
        )
