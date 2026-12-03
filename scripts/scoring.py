"""
XC Ski Labs — XC Ski Race Scoring System
14 criteria, 1-5 scale, weighted overall_score = round((weighted_sum/70.0)*100)
Weights: altitude=0.5, competitive_depth=1.5, all other 12 criteria=1.0 (max sum=70.0)
Tiers: T1 (>=80), T2 (>=60), T3 (>=45), T4 (<45)
Prestige override: p5 + score>=75 → T1, p5 + score<75 → T2 cap, p4 = 1-tier promotion (not into T1)
"""

from __future__ import annotations

import json
import re
from pathlib import Path

CRITERIA = [
    "distance",
    "elevation",
    "altitude",
    "field_size",
    "prestige",
    "international_draw",
    "course_technicality",
    "snow_reliability",
    "grooming_quality",
    "accessibility",
    "community",
    "scenery",
    "organization",
    "competitive_depth",
]

CRITERIA_WEIGHTS: dict[str, float] = {
    "distance": 1.0,
    "elevation": 1.0,
    "altitude": 0.5,
    "field_size": 1.0,
    "prestige": 1.0,
    "international_draw": 1.0,
    "course_technicality": 1.0,
    "snow_reliability": 1.0,
    "grooming_quality": 1.0,
    "accessibility": 1.0,
    "community": 1.0,
    "scenery": 1.0,
    "organization": 1.0,
    "competitive_depth": 1.5,
}

MAX_WEIGHTED_SCORE: float = sum(5.0 * CRITERIA_WEIGHTS[c] for c in CRITERIA)

TIER_THRESHOLDS = {
    1: 80,
    2: 60,
    3: 45,
    4: 0,
}


def _parse_score(raw):
    """Safely parse a score value. Handles str, float, int, None."""
    if raw is None or raw == "":
        return None
    try:
        val = float(raw)
        return round(val)
    except (ValueError, TypeError):
        return None


def calculate_overall_score(ratings: dict) -> int:
    """Calculate weighted overall score from individual criterion ratings (1-5 scale)."""
    total = 0.0
    for criterion in CRITERIA:
        val = _parse_score(ratings.get(criterion))
        if val is None:
            raise ValueError(f"Missing or invalid score for '{criterion}'")
        if not 1 <= val <= 5:
            raise ValueError(f"Score for '{criterion}' must be 1-5, got {val}")
        total += val * CRITERIA_WEIGHTS[criterion]
    return round((total / MAX_WEIGHTED_SCORE) * 100)


def determine_tier(overall_score: int, prestige: int = None) -> int:
    """Determine tier with optional prestige override."""
    # Base tier from score
    if overall_score >= TIER_THRESHOLDS[1]:
        base_tier = 1
    elif overall_score >= TIER_THRESHOLDS[2]:
        base_tier = 2
    elif overall_score >= TIER_THRESHOLDS[3]:
        base_tier = 3
    else:
        base_tier = 4

    # Prestige overrides
    if prestige == 5:
        if overall_score >= 75:
            return 1
        else:
            return min(base_tier, 2)  # Cap at T2
    elif prestige == 4:
        # 1-tier promotion, but not into T1
        promoted = max(base_tier - 1, 2)
        return min(promoted, base_tier)  # Don't worsen

    return base_tier


def tier_label(tier: int) -> str:
    return f"TIER {tier}"


def score_race(ratings: dict) -> dict:
    """Score a race and return full rating result."""
    overall = calculate_overall_score(ratings)
    prestige = _parse_score(ratings.get("prestige"))
    tier = determine_tier(overall, prestige)

    return {
        "overall_score": overall,
        "tier": tier,
        "tier_label": tier_label(tier),
        **{c: _parse_score(ratings[c]) for c in CRITERIA},
    }


_PRESTIGE_NOTE_TOKENS = ("prestige", "cannot enter", "caps at", "p5 + score")
_PAREN_THRESHOLD_RE = re.compile(r"\(\s*(?:>=\s*(?:45|60|80)|<\s*45)\s*\)")
_PAREN_RANGE_RE = re.compile(r"\(\s*(?:45\s*[-–]\s*59|60\s*[-–]\s*79|80\s*[-–]\s*100|0\s*[-–]\s*44)\s*\)")
_INLINE_THRESHOLD_RE = re.compile(r"(?<![(\w])(?:>=\s*(?:45|60|80)|<\s*45)\b(?!\s*\))")

_TIER_PAREN_THRESHOLD = {1: "(>=80)", 2: "(>=60)", 3: "(>=45)", 4: "(<45)"}
_TIER_PAREN_RANGE = {1: "(>=80)", 2: "(60-79)", 3: "(45-59)", 4: "(<45)"}
_TIER_INLINE_THRESHOLD = {1: ">= 80", 2: ">= 60", 3: ">= 45", 4: "< 45"}


def _refresh_tier_note(note: str, old_score: int | None, new_score: int, old_tier: int | None, new_tier: int) -> str:
    """Update stale numeric score/tier references in tier_note after recalculation."""
    if not note:
        return note
    lower = note.lower()
    has_prestige_prose = any(tok in lower for tok in _PRESTIGE_NOTE_TOKENS)
    if old_tier is not None and old_tier != new_tier and has_prestige_prose:
        if new_tier == 1 and ("prestige 5" in lower or "p5" in lower):
            return f"Score {new_score} (Prestige 5) confirms TIER 1."
        if new_tier == 2 and ("prestige 5" in lower or "p5" in lower) and new_score < 75:
            return f"Prestige 5 with score < 75 caps at TIER 2 (score {new_score})."
        return f"Score {new_score} places in TIER {new_tier}."

    updated = note
    updated = re.sub(r"\b(Score|score)(\s+is)?\s+\d+\b", rf"\g<1>\g<2> {new_score}", updated)
    updated = re.sub(r"\b(raw\s+score\s+)\d+\b", rf"\g<1>{new_score}", updated, flags=re.IGNORECASE)
    updated = re.sub(r"\b(raw\s+T[1-4]\s*)\(\d+\)", rf"\g<1>({new_score})", updated)
    if old_score is not None and old_score != new_score:
        updated = re.sub(
            rf"(?<![<>!=])(?<!prestige)(?<!Prestige)=\s*{old_score}\b(?!\.\d)",
            f"= {new_score}",
            updated,
        )
    if not has_prestige_prose:
        updated = re.sub(r"\b(tier)\s+[1-4]\b", lambda m: f"{m.group(1)} {new_tier}", updated, flags=re.IGNORECASE)
        updated = re.sub(r"\bT[1-4]\b", f"T{new_tier}", updated)
        if new_tier in _TIER_PAREN_THRESHOLD:
            updated = _PAREN_THRESHOLD_RE.sub(_TIER_PAREN_THRESHOLD[new_tier], updated)
            updated = _PAREN_RANGE_RE.sub(_TIER_PAREN_RANGE[new_tier], updated)
            updated = _INLINE_THRESHOLD_RE.sub(_TIER_INLINE_THRESHOLD[new_tier], updated)
    return updated


def recalculate_scores(race_data_dir: Path | None = None, *, dry_run: bool = False) -> list[dict]:
    """Recalculate overall_score, tier, tier_label (and refresh stale notes) across race-data/*.json."""
    data_dir = race_data_dir or Path(__file__).resolve().parent.parent / "race-data"
    changes: list[dict] = []
    for path in sorted(data_dir.glob("*.json")):
        if path.name == "_schema.json":
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        race = data.get("race", {})
        rating = race.get("nordic_lab_rating")
        if not isinstance(rating, dict):
            continue
        old_score = rating.get("overall_score")
        old_tier = rating.get("tier")
        old_label = rating.get("tier_label")
        new_score = calculate_overall_score(rating)
        new_tier = determine_tier(new_score, _parse_score(rating.get("prestige")))
        new_label = tier_label(new_tier)

        old_tier_note = rating.get("tier_note")
        new_tier_note = _refresh_tier_note(old_tier_note, old_score, new_score, old_tier, new_tier) if isinstance(old_tier_note, str) else old_tier_note

        if (
            old_score != new_score
            or old_tier != new_tier
            or old_label != new_label
            or old_tier_note != new_tier_note
        ):
            changes.append({
                "slug": race.get("slug", path.stem),
                "old_score": old_score,
                "new_score": new_score,
                "old_tier": old_tier,
                "new_tier": new_tier,
            })
            if not dry_run:
                rating["overall_score"] = new_score
                rating["tier"] = new_tier
                rating["tier_label"] = new_label
                if new_tier_note is not None:
                    rating["tier_note"] = new_tier_note
                path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return changes


if __name__ == "__main__":
    # Example: Vasaloppet
    example = {
        "distance": 5,       # 90km
        "elevation": 3,       # ~850m
        "altitude": 2,        # 350m start
        "field_size": 5,      # 16,000
        "prestige": 5,        # Founded 1922, THE race
        "international_draw": 5,
        "course_technicality": 3,
        "snow_reliability": 5,
        "grooming_quality": 5,
        "accessibility": 4,
        "community": 5,
        "scenery": 4,
        "organization": 5,
        "competitive_depth": 5,
    }
    result = score_race(example)
    print(f"Vasaloppet: {result['overall_score']}% — {result['tier_label']}")
