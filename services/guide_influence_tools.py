"""Bounded sector and influence tools for Civic Guide.

These helpers expose a deliberately small projection of the existing sector
tables.  The model receives neither a database handle nor arbitrary query
access; it can only search tracked entities and request a capped influence
summary for one resolved entity.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from sqlalchemy import or_

from models.database import SessionLocal
from services.sector_queries import (
    SectorConfig,
    get_entity_contract_summary,
    get_entity_detail,
    get_entity_donations,
    get_entity_enforcement,
    get_entity_lobbying,
    get_entity_lobbying_summary,
)
from utils.sanitize import escape_like


_SECTOR_ORDER = (
    "agriculture",
    "chemicals",
    "defense",
    "education",
    "energy",
    "finance",
    "health",
    "tech",
    "telecom",
    "transportation",
)

_SECTOR_ALIASES = {
    "agriculture": "agriculture",
    "chemical": "chemicals",
    "chemicals": "chemicals",
    "defense": "defense",
    "education": "education",
    "energy": "energy",
    "finance": "finance",
    "financial": "finance",
    "health": "health",
    "healthcare": "health",
    "tech": "tech",
    "technology": "tech",
    "telecom": "telecom",
    "telecommunications": "telecom",
    "transportation": "transportation",
}


@lru_cache(maxsize=1)
def _sector_configs() -> dict[str, SectorConfig]:
    """Load sector metadata lazily to avoid router-import cycles at startup."""
    from models.finance_models import (
        FinanceEnforcement,
        FinanceGovernmentContract,
        FinanceLobbyingRecord,
        SECFiling,
        TrackedInstitution,
    )
    from models.health_models import (
        HealthEnforcement,
        HealthGovernmentContract,
        HealthLobbyingRecord,
        SECHealthFiling,
        TrackedCompany,
    )
    from models.tech_models import (
        FTCEnforcement,
        GovernmentContract,
        LobbyingRecord,
        SECTechFiling,
        TrackedTechCompany,
    )
    from routers.agriculture import config as agriculture_config
    from routers.chemicals import config as chemicals_config
    from routers.defense import config as defense_config
    from routers.education import config as education_config
    from routers.energy import config as energy_config
    from routers.telecom import config as telecom_config
    from routers.transportation import config as transportation_config

    finance_config = SectorConfig(
        prefix="/finance",
        tag="finance",
        entity_label="institutions",
        entity_id_field="institution_id",
        entity_type_donations="finance",
        entity_type_stock="institution",
        entity_model=TrackedInstitution,
        lobbying_model=FinanceLobbyingRecord,
        contract_model=FinanceGovernmentContract,
        enforcement_model=FinanceEnforcement,
        filing_model=SECFiling,
    )
    health_config = SectorConfig(
        prefix="/health",
        tag="health",
        entity_label="companies",
        entity_id_field="company_id",
        entity_type_donations="health",
        entity_type_stock="company",
        entity_model=TrackedCompany,
        lobbying_model=HealthLobbyingRecord,
        contract_model=HealthGovernmentContract,
        enforcement_model=HealthEnforcement,
        filing_model=SECHealthFiling,
    )
    tech_config = SectorConfig(
        prefix="/tech",
        tag="tech",
        entity_label="companies",
        entity_id_field="company_id",
        entity_type_donations="tech",
        entity_type_stock="tech_company",
        entity_model=TrackedTechCompany,
        lobbying_model=LobbyingRecord,
        contract_model=GovernmentContract,
        enforcement_model=FTCEnforcement,
        filing_model=SECTechFiling,
    )

    return {
        "agriculture": agriculture_config,
        "chemicals": chemicals_config,
        "defense": defense_config,
        "education": education_config,
        "energy": energy_config,
        "finance": finance_config,
        "health": health_config,
        "tech": tech_config,
        "telecom": telecom_config,
        "transportation": transportation_config,
    }


def _normalise_sector(value: Any, *, required: bool = True) -> str | None:
    raw = str(value or "").strip().casefold()
    if not raw and not required:
        return None
    sector = _SECTOR_ALIASES.get(raw)
    if sector is None:
        raise ValueError(
            "Sector must be agriculture, chemicals, defense, education, energy, "
            "finance, health, tech, telecom, or transportation."
        )
    return sector


def _profile_path(sector: str, entity_id: str) -> str:
    prefix = "technology" if sector == "tech" else sector
    return f"/{prefix}/{entity_id}"


def _profile_url(path: str) -> str:
    return f"https://app.wethepeople.place{path}"


def search_sector_entities(
    query: str,
    sector: str = "",
    limit: int = 6,
) -> dict[str, Any]:
    """Search tracked companies and institutions across supported sectors."""
    term = str(query or "").strip()[:120]
    if not term:
        return {"error": "Provide a company, institution, ticker, or entity name."}
    selected_sector = _normalise_sector(sector, required=False)
    limit = max(1, min(int(limit or 6), 10))
    sectors = (selected_sector,) if selected_sector else _SECTOR_ORDER
    pattern = f"%{escape_like(term)}%"
    configs = _sector_configs()

    db = SessionLocal()
    try:
        matches: list[dict[str, Any]] = []
        for sector_name in sectors:
            config = configs[sector_name]
            model = config.entity_model
            entity_id_column = getattr(model, config.entity_id_field)
            rows = (
                db.query(model)
                .filter(
                    model.is_active == 1,
                    or_(
                        model.display_name.ilike(pattern, escape="\\"),
                        entity_id_column.ilike(pattern, escape="\\"),
                        model.ticker.ilike(pattern, escape="\\"),
                    ),
                )
                .order_by(model.display_name.asc())
                .limit(limit)
                .all()
            )
            for row in rows:
                entity_id = str(getattr(row, config.entity_id_field))
                path = _profile_path(sector_name, entity_id)
                name = str(row.display_name or entity_id)
                ticker = str(row.ticker or "")
                exact = int(term.casefold() in {name.casefold(), ticker.casefold(), entity_id.casefold()})
                matches.append({
                    "sector": sector_name,
                    "entity_id": entity_id,
                    "entity_kind": "institution" if sector_name == "finance" else "company",
                    "name": name,
                    "ticker": row.ticker,
                    "sector_type": row.sector_type,
                    "headquarters": row.headquarters,
                    "profile_path": path,
                    "source_url": _profile_url(path),
                    "_exact": exact,
                })

        matches.sort(key=lambda item: (-item.pop("_exact"), item["name"].casefold()))
        matches = matches[:limit]
        return {
            "query": term,
            "sector_filter": selected_sector,
            "matches": matches,
            "sources": [
                {
                    "label": f"WeThePeople - {item['name']} profile",
                    "url": item["source_url"],
                }
                for item in matches
            ],
        }
    finally:
        db.close()


def get_entity_influence(
    sector: str,
    entity_id: str,
    limit: int = 6,
) -> dict[str, Any]:
    """Return a bounded, source-backed influence summary for one entity."""
    sector_name = _normalise_sector(sector)
    identifier = str(entity_id or "").strip()[:120]
    if not identifier:
        return {"error": "Provide the entity ID returned by search_sector_entities."}
    limit = max(1, min(int(limit or 6), 10))
    config = _sector_configs()[sector_name]

    db = SessionLocal()
    try:
        detail = get_entity_detail(db, config, identifier)
        if detail is None:
            return {
                "error": "No active tracked entity matched that sector and entity ID.",
                "sector": sector_name,
                "entity_id": identifier,
            }

        detail = dict(detail)
        stock = detail.pop("latest_stock", None) or {}
        metrics = {key: stock.get(key) for key in ("market_cap", "pe_ratio", "profit_margin", "eps")}
        market_data = {"available": False}
        if (stock.get("snapshot_date") and detail.get("ticker")
                and stock.get("ticker") == detail["ticker"]
                and any(value is not None for value in metrics.values())):
            market_data = {
                "available": True,
                "snapshot_date": stock["snapshot_date"],
                "ticker": stock["ticker"],
                "source_url": _profile_url(_profile_path(sector_name, identifier)),
                **metrics,
            }

        lobbying_summary = get_entity_lobbying_summary(db, config, identifier) or {}
        lobbying = get_entity_lobbying(db, config, identifier, limit=limit, offset=0) or {}
        donations = get_entity_donations(db, config, identifier, limit=limit, offset=0) or {}
        contract_summary = get_entity_contract_summary(db, config, identifier) or {}
        enforcement = get_entity_enforcement(db, config, identifier, limit=limit, offset=0) or {}

        lobbying_filings = []
        for filing in (lobbying.get("filings") or [])[:limit]:
            item = dict(filing)
            filing_uuid = str(item.get("filing_uuid") or "").strip()
            item["source_url"] = (
                f"https://lda.senate.gov/filings/public/filing/{filing_uuid}/"
                if filing_uuid
                else None
            )
            lobbying_filings.append(item)

        donation_rows = [dict(item) for item in (donations.get("donations") or [])[:limit]]
        enforcement_rows = []
        for action in (enforcement.get("actions") or [])[:limit]:
            item = dict(action)
            item["source_url"] = item.get("case_url")
            enforcement_rows.append(item)

        path = _profile_path(sector_name, identifier)
        sources: list[dict[str, str]] = [{
            "label": f"WeThePeople - {detail.get('display_name') or identifier} profile",
            "url": _profile_url(path),
        }]
        for filing in lobbying_filings:
            if filing.get("source_url"):
                sources.append({
                    "label": f"Senate LDA filing - {filing.get('filing_year') or 'record'}",
                    "url": filing["source_url"],
                })
        for donation in donation_rows:
            if donation.get("source_url"):
                sources.append({
                    "label": f"FEC record - {donation.get('candidate_name') or donation.get('committee_name') or 'contribution'}",
                    "url": donation["source_url"],
                })
        for action in enforcement_rows:
            if action.get("source_url"):
                sources.append({
                    "label": f"Enforcement source - {action.get('case_title') or 'case'}",
                    "url": action["source_url"],
                })
        if float(contract_summary.get("total_amount") or 0) > 0:
            sources.append({
                "label": "USAspending.gov - federal award data",
                "url": "https://www.usaspending.gov/",
            })

        unique_sources = []
        seen_urls = set()
        for source in sources:
            if source["url"] in seen_urls:
                continue
            seen_urls.add(source["url"])
            unique_sources.append(source)
            if len(unique_sources) == 12:
                break

        return {
            "sector": sector_name,
            "entity_id": identifier,
            "profile_path": path,
            "profile": detail,
            "lobbying": {
                "summary": lobbying_summary,
                "filings": lobbying_filings,
            },
            "donations": {
                "total_records": donations.get("total") or 0,
                "total_amount": donations.get("total_amount") or 0,
                "records": donation_rows,
            },
            "contracts": contract_summary,
            "enforcement": {
                "total_records": enforcement.get("total") or 0,
                "total_penalties": enforcement.get("total_penalties") or 0,
                "actions": enforcement_rows,
            },
            "market_data": market_data,
            "interpretation_note": (
                "These records show documented financial and policy relationships; "
                "they do not by themselves establish causation or improper conduct."
            ),
            "sources": unique_sources,
        }
    finally:
        db.close()


INFLUENCE_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "search_sector_entities",
            "description": (
                "Find tracked companies or financial institutions by name, ticker, or ID "
                "across WeThePeople's ten sectors. Use this before requesting influence data."
            ),
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "minLength": 1, "maxLength": 120},
                    "sector": {"type": "string", "maxLength": 32},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 10},
                },
                "required": ["query", "sector", "limit"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_entity_influence",
            "description": (
                "Get a bounded evidence summary for one resolved entity: lobbying, "
                "political donations, federal contract totals, enforcement actions, and dated market fundamentals."
            ),
            "strict": True,
            "parameters": {
                "type": "object",
                "properties": {
                    "sector": {"type": "string", "minLength": 1, "maxLength": 32},
                    "entity_id": {"type": "string", "minLength": 1, "maxLength": 120},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 10},
                },
                "required": ["sector", "entity_id", "limit"],
                "additionalProperties": False,
            },
        },
    },
]
