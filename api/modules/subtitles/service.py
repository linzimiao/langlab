"""Build a deterministic RenderDocument from the listening transcript."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from .schemas import (
    FoldGroup,
    RenderDocument,
    RenderLayer,
    RenderMode,
    RenderRequest,
    RenderToken,
    TokenAnchor,
)

LAYER_LABELS = {
    "tone": "语调",
    "stress": "重音",
    "pause": "停顿",
    "filler": "填充词",
    "repair": "修正",
    "linking": "连读弱读",
    "syntax": "句法层级",
}
LAYER_ORDER = tuple(LAYER_LABELS)

FILLERS = {"um", "uh", "er", "ah", "hmm"}
CONTENT = {
    "commitment",
    "ownership",
    "customer",
    "because",
    "important",
    "really",
    "actually",
    "understand",
    "something",
    "everything",
    "conversation",
    "opportunity",
    "responsibility",
}
SPOKEN_PAIRS = {
    ("i", "am"): ("I'm", ""),
    ("i", "m"): ("I'm", ""),
    ("going", "to"): ("gonna", ""),
    ("want", "to"): ("wanna", ""),
    ("do", "you"): ("d'you", ""),
    ("because",): ("'cause",),
    ("them",): ("'em",),
}
FOLD_LABELS = {
    "filler": "填充词",
    "repair": "自我修正",
    "contraction": "缩略",
}


def _norm(text: str) -> str:
    return re.sub(r"[^a-z']", "", text.lower())


def _layer_list(enabled: list[str] | None) -> list[RenderLayer]:
    return [
        RenderLayer(id=layer, label=LAYER_LABELS[layer], enabled=layer in enabled if enabled is not None else True)
        for layer in LAYER_ORDER
    ]


def render(conn, request: RenderRequest, transcript_source) -> RenderDocument:
    source = transcript_source.get(conn, request.source_id)
    mode: RenderMode = request.mode
    layers = _layer_list([str(item) for item in request.layers] if request.layers else None)

    tokens: list[RenderToken] = []
    groups: dict[str, FoldGroup] = {}
    group_members: dict[str, list[str]] = defaultdict(list)
    ordinal = 0

    for cue in source.cues:
        phenomena = list(cue.phenomena)
        cue_tokens: list[RenderToken] = []
        for index, word in enumerate(cue.words):
            surface = word.surface
            normalized = _norm(surface)
            start_ms = round(word.start * 1000)
            end_ms = round(word.end * 1000)
            kinds = {
                item.phenomenon_kind
                for item in phenomena
                if start_ms < round(item.end * 1000) and end_ms > round(item.start * 1000)
            }
            next_word = cue.words[index + 1] if index + 1 < len(cue.words) else None
            pause = max(0, round((next_word.start - word.end) * 1000)) if next_word else 0
            if pause < 120:
                pause = 0
            chunk_depth = 1
            midpoint = (start_ms + end_ms) // 2
            for unit in source.units:
                if unit.level != "chunk" or unit.parent_id != cue.id:
                    continue
                if round(unit.start * 1000) <= midpoint < round(unit.end * 1000):
                    chunk_depth = 2
                    break
            flags: list[str] = []
            if "filler" in kinds or normalized in FILLERS:
                flags.append("filler")
            if "self_repair" in kinds:
                flags.append("repair")
            if "contraction" in kinds or "'" in surface:
                flags.append("contraction")
            linking = "none"
            if kinds & {"linking", "elision", "assimilation", "flapping"}:
                linking = "connected"
            elif "weak_form" in kinds:
                linking = "weak"
            if linking != "none":
                flags.append(linking)
            tone = "neutral"
            if index == len(cue.words) - 1:
                stripped = cue.text.rstrip()
                tone = "rise" if stripped.endswith("?") else "fall" if stripped.endswith((".", "!")) else "neutral"
            stress = "primary" if normalized in CONTENT or len(normalized) >= 7 else "secondary" if len(normalized) >= 4 else "none"
            token = RenderToken(
                id=str(word.id),
                ordinal=ordinal,
                sentence_id=str(cue.id),
                speaker=cue.speaker,
                text=surface,
                start_ms=start_ms,
                end_ms=end_ms,
                anchor=TokenAnchor(
                    segment_id=source.segment.id,
                    alignment_unit_id=word.id,
                    start_ms=start_ms,
                    end_ms=end_ms,
                ),
                tone=tone,
                stress=stress,
                pause_after_ms=pause,
                flags=flags,
                linking=linking,
                syntax_depth=chunk_depth,
                omitted=mode in ("clean", "rewritten") and ("filler" in flags or "repair" in flags),
            )
            tokens.append(token)
            cue_tokens.append(token)
            ordinal += 1

        # Common spoken reductions. Empty text means "not rendered in spoken mode".
        for index, token in enumerate(cue_tokens):
            normalized = _norm(token.text)
            pair = (normalized, _norm(cue_tokens[index + 1].text)) if index + 1 < len(cue_tokens) else None
            replacement = SPOKEN_PAIRS.get(pair) if pair else None
            single = SPOKEN_PAIRS.get((normalized,))
            if replacement:
                token.spoken_text = replacement[0]
                if len(replacement) > 1:
                    cue_tokens[index + 1].spoken_text = replacement[1]
            elif single:
                token.spoken_text = single[0]
            else:
                token.spoken_text = token.text
            token.clean_text = token.text
            token.written_text = token.text

        for token in cue_tokens:
            if not ({"filler", "repair", "contraction"} & set(token.flags)):
                continue
            kind = "filler" if "filler" in token.flags else "repair" if "repair" in token.flags else "contraction"
            group_id = f"fg-{cue.id}-{kind}"
            group_members[group_id].append(token.id)
            token.fold_group_id = group_id
            if group_id not in groups:
                groups[group_id] = FoldGroup(
                    id=group_id,
                    kind=kind,
                    label=FOLD_LABELS[kind],
                    default_collapsed=False,
                    expanded_text=None,
                )

    for group_id, member_ids in group_members.items():
        group = groups[group_id]
        group.member_token_ids = member_ids
        group.leader_token_id = member_ids[0]
        for token in tokens:
            if token.id == member_ids[0]:
                token.is_fold_leader = True
                break
        if group.kind == "contraction":
            leader = next((token for token in tokens if token.id == member_ids[0]), None)
            if leader is not None:
                group.expanded_text = " ".join(
                    token.text for token in tokens if token.id in member_ids and token.text
                )

    if mode in ("clean", "rewritten"):
        for group in groups.values():
            group.default_collapsed = True

    return RenderDocument(
        document_id=f"listening:{source.segment.id}",
        source_module="listening",
        source_id=source.segment.id,
        language_tag="en",
        script="Latn",
        direction="ltr",
        mode=mode,
        layers=layers,
        tokens=tokens,
        fold_groups=sorted(groups.values(), key=lambda item: item.id),
        stats={
            "tokens": len(tokens),
            "sentences": len(source.cues),
            "fold_groups": len(groups),
            "duration_ms": round(source.media.duration_seconds * 1000),
        },
    )


def capabilities() -> dict[str, Any]:
    return {
        "module": "subtitles",
        "status": "mvp",
        "contract_version": "1.0.0",
        "source_modules": ["listening"],
        "modes": ["faithful", "clean", "dual", "rewritten"],
        "layers": [{"id": layer, "label": LAYER_LABELS[layer]} for layer in LAYER_ORDER],
        "features": [
            "data-only RenderDocument (no HTML)",
            "token anchors for precise seek",
            "fold groups shared by subtitles and reading",
            "seven visual encodings: tone, stress, pause, filler, repair, linking, syntax",
        ],
        "next_steps": ["persisted subtitle preferences", "reading rewrite spans", "streaming render"],
    }
