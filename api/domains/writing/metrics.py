"""Deterministic writing metrics and rule-based feedback.

The MVP deliberately does not score grammar or claim to know whether a draft is
"correct".  Every number below is computed from observable text properties and
is returned with a formula/explanation so the learner can audit it.
"""

from __future__ import annotations

import difflib
import re
from collections import Counter
from typing import Any

METRIC_VERSION = "writing-metrics-1.0"
MSTTR_WINDOW = 50

WORD_RE = re.compile(r"[A-Za-z]+(?:['’\-][A-Za-z]+)*")
CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
CJK_RUN_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]{2,}")
SENTENCE_RE = re.compile(r"[^.!?。！？]+[.!?。！？]?")
ADJACENT_RE = re.compile(r"\b([A-Za-z]+)\s+\1\b", re.IGNORECASE)

CLAUSE_MARKERS = {
    "because", "although", "though", "while", "when", "if", "unless", "since",
    "after", "before", "which", "who", "whom", "whose", "where", "that",
    "whether", "so", "but", "and", "or", "yet", "whereas",
}

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "then", "than", "so", "to",
    "of", "in", "on", "at", "for", "from", "with", "by", "as", "is", "are",
    "was", "were", "be", "been", "being", "am", "do", "does", "did", "have",
    "has", "had", "i", "you", "he", "she", "it", "we", "they", "me", "him",
    "her", "us", "them", "my", "your", "his", "its", "our", "their", "this",
    "that", "these", "those", "not", "no", "yes", "very", "really", "just",
    "can", "could", "will", "would", "should", "may", "might", "must", "about",
}

# Only a small, explicit list.  This is a basic spell-check, not a dictionary.
MISSPELLINGS = {
    "recieve": "receive", "recieved": "received", "definately": "definitely",
    "seperate": "separate", "occured": "occurred", "occuring": "occurring",
    "teh": "the", "wich": "which", "becuase": "because", "freind": "friend",
    "alot": "a lot", "untill": "until", "begining": "beginning",
    "writting": "writing", "adress": "address", "arguement": "argument",
    "enviroment": "environment", "existance": "existence", "maintainance": "maintenance",
}

SYNONYMS = {
    "good": ["effective", "strong", "useful"],
    "great": ["effective", "strong", "valuable"],
    "bad": ["weak", "ineffective", "poor"],
    "very": ["especially", "particularly"],
    "important": ["essential", "critical"],
    "thing": ["point", "factor", "detail"],
    "things": ["points", "factors", "details"],
    "make": ["create", "build", "produce"],
    "get": ["obtain", "gain", "receive"],
    "show": ["demonstrate", "illustrate"],
    "need": ["require", "call for"],
    "help": ["support", "assist"],
    "big": ["major", "significant"],
    "nice": ["thoughtful", "helpful"],
    "said": ["noted", "explained"],
    "look": ["examine", "review"],
}

PRIORITY = {
    "native_ratio_high": 0,
    "target_coverage_low": 1,
    "repetition": 2,
    "short_sentences": 3,
    "spelling": 4,
    "stretch": 9,
}


def _tokens(text: str) -> list[str]:
    return [match.group(0).lower().replace("’", "'") for match in WORD_RE.finditer(text)]


def _normalize(text: str) -> str:
    value = text.lower().replace("’", "'")
    value = re.sub(r"[^a-z0-9'\s-]", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def normalize_text(text: str) -> str:
    """Public helper used by the writing service for item matching."""

    return _normalize(text)


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in SENTENCE_RE.findall(text) if part.strip()]


def _round(value: float | None, digits: int = 4) -> float | None:
    return None if value is None else round(float(value), digits)


def _msttr(tokens: list[str]) -> float:
    if not tokens:
        return 0.0
    if len(tokens) <= MSTTR_WINDOW:
        return len(set(tokens)) / len(tokens)
    windows = [
        len(set(tokens[index:index + MSTTR_WINDOW])) / MSTTR_WINDOW
        for index in range(0, len(tokens) - MSTTR_WINDOW + 1, MSTTR_WINDOW)
    ]
    return sum(windows) / len(windows) if windows else len(set(tokens)) / len(tokens)


def target_match(text: str, target_items: list[dict[str, Any]]) -> tuple[list[str], list[dict[str, Any]]]:
    normalized = f" {_normalize(text)} "
    matched: list[str] = []
    missing: list[dict[str, Any]] = []
    for item in target_items:
        term = str(item.get("text") or item.get("term") or "").strip()
        key = _normalize(term)
        if not key:
            continue
        if f" {key} " in normalized:
            matched.append(term)
        else:
            missing.append(item)
    return matched, missing


def _spelling_issues(tokens: list[str]) -> list[dict[str, str]]:
    issues = []
    seen: set[str] = set()
    for token in tokens:
        correction = MISSPELLINGS.get(token)
        if correction and token not in seen:
            seen.add(token)
            issues.append({"word": token, "suggestion": correction})
    return issues


def compute_metrics(text: str, target_items: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    target_items = target_items or []
    tokens = _tokens(text)
    cjk = CJK_RE.findall(text)
    sentences = _sentences(text)
    word_count = len(tokens)
    unique = len(set(tokens))
    ttr = unique / word_count if word_count else 0.0
    avg_sentence_length = word_count / len(sentences) if sentences else 0.0
    markers = [token for token in tokens if token in CLAUSE_MARKERS]
    matched, missing = target_match(text, target_items)
    coverage = (len(matched) / len(target_items)) if target_items else None

    content_words = [token for token in tokens if token not in STOPWORDS and len(token) > 2]
    counts = Counter(content_words)
    repeated = [
        {"word": word, "count": count, "synonyms": SYNONYMS.get(word, [])[:3]}
        for word, count in counts.most_common(8)
        if count >= 2
    ]
    adjacent = [match.group(0) for match in ADJACENT_RE.finditer(text)]
    spelling = _spelling_issues(tokens)
    native_ratio = len(cjk) / (word_count + len(cjk)) if (word_count + len(cjk)) else 0.0

    checks: list[dict[str, str]] = []
    if native_ratio >= 0.15:
        checks.append({
            "code": "native_ratio_high",
            "severity": "warn",
            "detail": f"母语字符 {len(cjk)} / 总 token {word_count + len(cjk)} = {native_ratio:.0%}",
        })
    if coverage is not None and coverage < 0.6:
        checks.append({
            "code": "target_coverage_low",
            "severity": "warn",
            "detail": f"目标表达覆盖 {len(matched)}/{len(target_items)}",
        })
    if sum(item["count"] - 1 for item in repeated) >= 3:
        checks.append({
            "code": "repetition",
            "severity": "warn",
            "detail": "重复内容词：" + "、".join(f"{item['word']}×{item['count']}" for item in repeated[:4]),
        })
    if sentences and word_count >= 12 and avg_sentence_length < 7:
        checks.append({
            "code": "short_sentences",
            "severity": "warn",
            "detail": f"平均句长 {avg_sentence_length:.1f} 词，共 {len(sentences)} 句",
        })
    if spelling or adjacent:
        checks.append({
            "code": "spelling",
            "severity": "warn",
            "detail": f"常见拼写 {len(spelling)} 处，相邻重复 {len(adjacent)} 处",
        })

    explanations = [
        {
            "metric": "native_ratio",
            "label": "母语占比",
            "formula": "CJK 字符数 / (英文词数 + CJK 字符数)",
            "note": "只统计中日韩统一表意文字；数字、标点和英文缩写不计入母语。",
        },
        {
            "metric": "ttr",
            "label": "词汇多样性 TTR",
            "formula": "不同英文词数 / 英文总词数",
            "note": "文本越长 TTR 通常越低，所以同时给出 MSTTR。",
        },
        {
            "metric": "msttr",
            "label": "MSTTR",
            "formula": f"每 {MSTTR_WINDOW} 词窗口的 TTR 平均值",
            "note": "不足一个窗口时退化为整体 TTR；用于减轻文本长度影响。",
        },
        {
            "metric": "avg_sentence_length",
            "label": "平均句长",
            "formula": "英文词数 / 句子数",
            "note": "按 . ! ? 。！？ 切句；不是语法正确性判断。",
        },
        {
            "metric": "clause_markers",
            "label": "从句标记",
            "formula": "because/although/which/when/if/that 等标记出现次数",
            "note": "标记多不等于句子一定更复杂，只作为可解释的提示。",
        },
        {
            "metric": "target_coverage",
            "label": "目标条目覆盖率",
            "formula": "草稿中出现的任务目标表达数 / 任务目标表达总数",
            "note": "按完整词组匹配；没有目标条目时显示为空。",
        },
        {
            "metric": "repetition",
            "label": "重复检查",
            "formula": "去除停用词后，内容词出现 ≥2 次的次数",
            "note": "只提示，不自动改写；同义替换需要学习者判断语境。",
        },
        {
            "metric": "spelling",
            "label": "基础拼写检查",
            "formula": "内置常见拼写表 + 相邻重复词检测",
            "note": "不是完整词典，也不判断语法；只覆盖明确列出的常见错误。",
        },
    ]

    return {
        "metric_version": METRIC_VERSION,
        "word_count": word_count,
        "cjk_chars": len(cjk),
        "token_count": word_count + len(cjk),
        "native_ratio": _round(native_ratio),
        "sentence_count": len(sentences),
        "avg_sentence_length": _round(avg_sentence_length, 2),
        "ttr": _round(ttr),
        "msttr": _round(_msttr(tokens)),
        "clause_markers": len(markers),
        "clause_markers_per_sentence": _round(len(markers) / len(sentences), 2) if sentences else 0.0,
        "target_coverage": _round(coverage),
        "target_matched": matched,
        "target_missing": missing,
        "target_total": len(target_items),
        "repeated": repeated,
        "adjacent_repeats": adjacent,
        "spelling": spelling,
        "checks": checks,
        "explanations": explanations,
    }


def diff_content(before: str, after: str) -> dict[str, Any]:
    before_tokens = _tokens(before)
    after_tokens = _tokens(after)
    matcher = difflib.SequenceMatcher(None, before_tokens, after_tokens)
    added: list[str] = []
    removed: list[str] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "insert"):
            added.extend(after_tokens[j1:j2])
        if tag in ("replace", "delete"):
            removed.extend(before_tokens[i1:i2])
    denominator = max(len(before_tokens), len(after_tokens), 1)
    return {
        "before_words": len(before_tokens),
        "after_words": len(after_tokens),
        "added_words": len(added),
        "removed_words": len(removed),
        "change_ratio": _round((len(added) + len(removed)) / denominator),
        "added": added[:40],
        "removed": removed[:40],
    }


def _first_cjk_phrase(text: str) -> str:
    match = CJK_RUN_RE.search(text)
    return match.group(0) if match else "中文片段"


def build_feedback(
    text: str, metrics: dict[str, Any], target_items: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    native_ratio = metrics.get("native_ratio") or 0.0
    if native_ratio >= 0.15:
        phrase = _first_cjk_phrase(text)
        items.append({
            "code": "native_ratio_high",
            "severity": "warn",
            "metric": "native_ratio",
            "message": f"母语占比 {native_ratio:.0%}，目标语输出不足。",
            "suggestion": f"把「{phrase}」这层意思先用英文写出主干（谁做什么），专有名词可以保留；然后再补原因或结果。",
            "evidence": {"native_ratio": native_ratio, "cjk_chars": metrics.get("cjk_chars")},
        })

    coverage = metrics.get("target_coverage")
    if coverage is not None and coverage < 0.6:
        missing = metrics.get("target_missing") or []
        term = str((missing[0] if missing else {}).get("text") or "任务目标表达")
        example = (missing[0].get("example") if missing else None) or term
        items.append({
            "code": "target_coverage_low",
            "severity": "warn",
            "metric": "target_coverage",
            "message": f"任务目标只覆盖了 {len(metrics.get('target_matched') or [])}/{metrics.get('target_total')} 个表达。",
            "suggestion": f"把「{term}」插进一个完整句，例如：{example}",
            "evidence": {"missing": [str((item or {}).get("text") or "") for item in missing[:5]]},
        })

    repeated = metrics.get("repeated") or []
    repeats = sum(int(item.get("count") or 0) - 1 for item in repeated)
    if repeats >= 3:
        first = repeated[0]
        word = str(first.get("word") or "")
        synonyms = [str(value) for value in (first.get("synonyms") or [])]
        replacement = (
            f"其余改用：{'、'.join(synonyms)}" if synonyms else "其余删除或与相邻内容合并"
        )
        items.append({
            "code": "repetition",
            "severity": "warn",
            "metric": "repetition",
            "message": f"「{word}」重复 {first.get('count')} 次，全文重复内容词 {repeats} 处。",
            "suggestion": f"保留最需要强调的一处，{replacement}；改完朗读一遍确认语气。",
            "evidence": {"top": repeated[:5]},
        })

    if metrics.get("sentence_count") and metrics.get("word_count", 0) >= 12 and (metrics.get("avg_sentence_length") or 0) < 7:
        sentences = _sentences(text)
        if len(sentences) >= 2:
            first = sentences[0].rstrip(".!?。！？")
            second = sentences[1].strip()
            demo = f"{first}, because {second[0].lower() + second[1:]}" if second else first
        else:
            demo = "把两个短句用 because / although / which 连接成一个完整句。"
        items.append({
            "code": "short_sentences",
            "severity": "warn",
            "metric": "avg_sentence_length",
            "message": f"平均句长 {metrics.get('avg_sentence_length')} 词，句子偏短。",
            "suggestion": f"示范合并（语义需你判断）：{demo}",
            "evidence": {"avg_sentence_length": metrics.get("avg_sentence_length")},
        })

    spelling = metrics.get("spelling") or []
    adjacent = metrics.get("adjacent_repeats") or []
    if spelling or adjacent:
        fixes = [f"{item['word']} → {item['suggestion']}" for item in spelling[:5]]
        if adjacent:
            fixes.append("相邻重复：" + "；".join(adjacent[:3]))
        items.append({
            "code": "spelling",
            "severity": "warn",
            "metric": "spelling",
            "message": f"发现 {len(spelling)} 处常见拼写与 {len(adjacent)} 处相邻重复。",
            "suggestion": "逐项替换并再读一遍：" + "；".join(fixes),
            "evidence": {"spelling": spelling, "adjacent": adjacent},
        })

    if not items:
        if target_items:
            term = str(target_items[0].get("text") or "目标表达")
            suggestion = f"指标稳定。下一步把「{term}」从短语扩展成一个带原因或结果的完整句。"
        else:
            suggestion = "指标稳定。下一步用 because / although / which 把两个短句合并，再检查主语是否清楚。"
        items.append({
            "code": "stretch",
            "severity": "info",
            "metric": "next_step",
            "message": "本轮没有触发明显的基础检查项。",
            "suggestion": suggestion,
            "evidence": {},
        })

    items.sort(key=lambda item: PRIORITY.get(str(item.get("code")), 8))
    return items[:2]
