from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from pymysql.err import IntegrityError as MysqlIntegrityError
from psycopg import IntegrityError as PgIntegrityError

from castfit.geometry import DIMENSIONS
from castfit.loose_match import LOOSE_COLUMNS, evaluate
from castfit.stores import find, require
from infra.auth import access
from infra.db import tx

router = APIRouter(prefix="/loose")


class LooseInput(BaseModel):
    code: str = Field(pattern=r"^L-[A-Z0-9-]{1,27}$")
    site: str = Field(min_length=2, max_length=100)
    jaw: str = Field(pattern=r"^[LR]$")
    span_mm: float | None = Field(default=None, gt=0, le=200)
    depth_mm: float | None = Field(default=None, gt=0, le=200)
    crown_mm: float | None = Field(default=None, gt=0, le=100)
    heel_mm: float | None = Field(default=None, gt=0, le=100)

    @model_validator(mode="after")
    def require_three_dimensions(self):
        if sum(getattr(self, name) is not None for name in DIMENSIONS) < 3:
            raise ValueError("散件至少要量三道尺寸")
        return self


class ConfirmInput(BaseModel):
    cast_code: str = Field(min_length=2, max_length=30)


def all_finds(db):
    return db.all("""SELECT l.*, c.title AS claimed_title
                     FROM loose_finds l
                     LEFT JOIN teaching_casts c ON l.claimed_cast=c.code
                     ORDER BY l.site, l.code""")


def active_claims(db, site):
    """同场当前有效（待核认/已核认）的目录件归属。"""
    rows = db.all("""SELECT claimed_cast FROM loose_finds
                     WHERE site=%s AND state IN ('claimed','confirmed')
                     FOR UPDATE""", (site,))
    return {row["claimed_cast"] for row in rows}


def run_matching(db, body, existing=None):
    """执行匹配并落库；同码重试走同一路径，不产生重复入账。"""
    cohort = db.all("SELECT * FROM teaching_casts WHERE jaw=%s ORDER BY code", (body.jaw,))
    owned = active_claims(db, body.site)
    if existing and existing["state"] in ("claimed", "confirmed"):
        owned.discard(existing["claimed_cast"])
    _, decision = evaluate(body.model_dump(), cohort, owned)
    row = body.model_dump()
    row.update({
        "state": "claimed" if decision["eligible"] else "pending",
        "claimed_cast": decision.get("nearest_cast") if decision["eligible"] else None,
        "nearest_cast": decision.get("nearest_cast"),
        "nearest_distance": decision.get("nearest_distance"),
        "lead_gap": decision.get("lead_gap"),
        "pending_reason": None if decision["eligible"] else decision["reason"],
    })
    return row, decision


def upsert(db, row, existing):
    if not existing:
        columns = LOOSE_COLUMNS
        slots = ", ".join("%s" for _ in columns)
        db.execute(f"INSERT INTO loose_finds ({', '.join(columns)}) VALUES ({slots})",
                   tuple(row[name] for name in columns))
        return "created"
    sets = ", ".join(f"{name}=%s" for name in LOOSE_COLUMNS if name != "code")
    params = tuple(row[name] for name in LOOSE_COLUMNS if name != "code") + (row["code"],)
    db.execute(
        f"UPDATE loose_finds SET {sets}, updated_at=CURRENT_TIMESTAMP WHERE code=%s",
        params,
    )
    return "updated"


@router.get("")
def list_finds(user=Depends(access())):
    with tx() as db:
        return all_finds(db)


@router.post("", status_code=201)
def register_find(body: LooseInput, user=Depends(access("operator", "admin"))):
    with tx() as db:
        existing = find(db, "loose_finds", body.code, lock=True)
        if existing and existing["site"] != body.site:
            raise HTTPException(409, "散件已登记在其他场次，不能跨场改挂")
        row, decision = run_matching(db, body, existing)
        try:
            outcome = upsert(db, row, existing)
        except (MysqlIntegrityError, PgIntegrityError):
            raise HTTPException(409, "同场该目录件已有归属，撞号散件留待负责人核认") from None
        saved = require(db, "loose_finds", body.code)
        saved["outcome"] = outcome
        saved["auto_claimed"] = decision["eligible"]
        return saved


@router.post("/{code}/confirm")
def confirm_find(code: str, body: ConfirmInput, user=Depends(access("admin"))):
    with tx() as db:
        loose = require(db, "loose_finds", code, lock=True)
        target = find(db, "teaching_casts", body.cast_code, lock=True)
        if not target:
            raise HTTPException(404, f"目录件 {body.cast_code} 无记录")
        if target["jaw"] != loose["jaw"]:
            raise HTTPException(409, "牙弓方向不一致，不能核认到该目录件")
        owner = db.one("""SELECT code FROM loose_finds
                          WHERE site=%s AND claimed_cast=%s AND state IN ('claimed','confirmed')
                          FOR UPDATE""", (loose["site"], body.cast_code))
        if owner and owner["code"] != code:
            raise HTTPException(409, f"{body.cast_code} 在本场已归 {owner['code']}，核认不能覆盖现有归属")
        try:
            db.execute("""UPDATE loose_finds SET state='confirmed', claimed_cast=%s,
                          pending_reason=NULL, updated_at=CURRENT_TIMESTAMP WHERE code=%s""",
                       (body.cast_code, code))
        except (MysqlIntegrityError, PgIntegrityError):
            raise HTTPException(409, "同场该目录件已有归属，核认不能覆盖现有归属") from None
        return require(db, "loose_finds", code)


@router.post("/{code}/withdraw")
def withdraw_find(code: str, user=Depends(access("admin"))):
    with tx() as db:
        loose = require(db, "loose_finds", code, lock=True)
        if loose["state"] not in ("claimed", "confirmed"):
            raise HTTPException(409, "只有已认领或已核认的散件可以撤回")
        db.execute("""UPDATE loose_finds SET state='withdrawn', claimed_cast=NULL,
                      pending_reason=NULL, updated_at=CURRENT_TIMESTAMP WHERE code=%s""",
                   (code,))
        return require(db, "loose_finds", code)
