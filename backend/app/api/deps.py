from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFound
from app.models.orm import Asset, Exchange
from app.schemas.api import Meta
from app.utils.timeutils import utcnow


def dataset() -> str:
    return get_settings().dataset


def meta() -> Meta:
    ds = dataset()
    return Meta(dataset=ds, is_sample_data=ds == "demo", generated_at=utcnow())


def get_asset(db: Session, ticker: str) -> tuple[Asset, Exchange]:
    row = db.execute(select(Asset, Exchange).join(Exchange).where(Asset.ticker == ticker.upper())).first()
    if row is None:
        raise NotFound("Asset", ticker)
    return row[0], row[1]
