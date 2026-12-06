"""Supplemental civic agendas and the posting intake topic.

These topics are intentionally separate from the sourced AP-NORC priority ranking.
"""

HEMP_CANNABIS_TOPIC = {
    "slug": "hemp-cannabis",
    "title": "Hemp & Cannabis",
    "summary": (
        "Federal and state policy on hemp, cannabis legalization and decriminalization, "
        "medical access, banking, taxation, public health, criminal justice, and regulation."
    ),
}

POLICE_CONDUCT_TOPIC = {
    "slug": "police-conduct",
    "title": "Police Conduct",
    "summary": (
        "Police use of force, misconduct, accountability, training, body cameras, "
        "qualified immunity, and independent oversight."
    ),
}

AI_SAFETY_TOPIC = {
    "slug": "ai-safety",
    "title": "AI Safety",
    "summary": (
        "Rules for safe and accountable artificial intelligence, including testing, "
        "transparency, deepfakes, cybersecurity, and protection from harmful automated decisions."
    ),
}

WARS_TOPIC = {
    "slug": "wars",
    "title": "Wars",
    "summary": (
        "U.S. involvement in wars and armed conflicts, military aid, war powers, "
        "diplomacy, peace negotiations, civilian protection, and the human and financial costs."
    ),
}

UNCATEGORIZED_TOPIC = {
    "slug": "uncategorized",
    "title": "New / Uncategorized",
    "summary": (
        "A temporary home for posts and videos that introduce a civic agenda not yet listed. "
        "Items can be reviewed and moved to a dedicated agenda later."
    ),
}

ADDITIONAL_AGENDA_TOPICS: tuple[dict[str, str], ...] = (
    HEMP_CANNABIS_TOPIC,
    POLICE_CONDUCT_TOPIC,
    AI_SAFETY_TOPIC,
    WARS_TOPIC,
)
POSTING_TOPICS: tuple[dict[str, str], ...] = (
    *ADDITIONAL_AGENDA_TOPICS,
    UNCATEGORIZED_TOPIC,
)


