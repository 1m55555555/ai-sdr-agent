from pathlib import Path
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import json
import os
import sqlite3
from contextlib import contextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import ValidationError

from .models import Call, Enterprise, Lead, Review
from .workflow import analyze

app = FastAPI(title="SDR · 销售线索工作台", version="0.1.0")
dump = lambda x: json.dumps(x, ensure_ascii=False)


@contextmanager
def db():
    con = sqlite3.connect(os.getenv("SDR_DB", "sdr.sqlite"), timeout=10)
    con.row_factory = sqlite3.Row
    try:
        with con:
            con.executescript("""
            CREATE TABLE IF NOT EXISTS leads(
             id TEXT PRIMARY KEY, version INTEGER, pending INTEGER, body TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE IF NOT EXISTS registry(name TEXT PRIMARY KEY, body TEXT);
            CREATE TABLE IF NOT EXISTS history(id TEXT, version INTEGER, reason TEXT, before TEXT, after TEXT,
             created TEXT DEFAULT CURRENT_TIMESTAMP);
            """)
            yield con
    finally:
        con.close()


def read(con, id):
    row = con.execute("SELECT * FROM leads WHERE id=?", (id,)).fetchone()
    if not row:
        raise HTTPException(404, "线索不存在")
    return dict(
        id=id, version=row["version"], created=row["created"], **json.loads(row["body"])
    )


@app.get("/", include_in_schema=False)
def home():
    if (WEB / "index.html").is_file():
        return FileResponse(WEB / "index.html")
    return RedirectResponse("/docs")


@app.get("/health")
def health():
    with db() as con:
        return dict(
            status="ok",
            enterprises=con.execute("SELECT COUNT(*) FROM registry").fetchone()[0],
            llm_configured=all(
                os.getenv(k) for k in ["SDR_LLM_BASE", "SDR_LLM_KEY", "SDR_MODEL"]
            ),
            web_configured=bool(os.getenv("SDR_SEARCH_URL")),
        )


@app.post("/enterprises", summary="导入独立核验过的企业记录")
def register(item: Enterprise):
    with db() as con:
        con.execute(
            "INSERT OR REPLACE INTO registry VALUES(?,?)",
            (item.name, item.model_dump_json()),
        )
    return {"name": item.name}


@app.post("/analyze", summary="分析一通电话，保存草稿与证据")
def process(call: Call):
    with db() as con:
        registry = [json.loads(r[0]) for r in con.execute("SELECT body FROM registry")]
    try:
        result = analyze(call, registry)
    except ValueError:
        raise HTTPException(422, "无法解析，请检查文本、长度和对话分段")
    id = uuid4().hex
    with db() as con:
        con.execute(
            "INSERT INTO leads(id,version,pending,body) VALUES(?,1,?,?)",
            (id, result["lead"]["need_human_review"], dump(result)),
        )
        return read(con, id)


@app.get("/leads", summary="分页查询，pending=true 只看待审")
def listing(
    pending: bool | None = None,
    limit: int = Query(30, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    with db() as con:
        rows = con.execute(
            """SELECT id,version,body FROM leads WHERE (? IS NULL OR pending=?)
                          ORDER BY rowid DESC LIMIT ? OFFSET ?""",
            (pending, pending, limit, offset),
        )
        return [summary(r) for r in rows]


@app.get("/leads/{id}")
def detail(id: str):
    with db() as con:
        return read(con, id)


@app.get("/leads/{id}/sql", response_model=Lead, summary="仅导出已通过的 15 字段线索")
def export(id: str):
    with db() as con:
        lead = read(con, id)["lead"]
    if lead["need_human_review"] or not lead["intent_level"]:
        raise HTTPException(409, "尚未审核")
    return lead


@app.post("/leads/{id}/review", summary="确认或修正线索，可显式提交核验过的别名")
def review(id: str, review: Review):
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        return apply_review(con, id, review)


def apply_review(con, id, review):
    data = read(con, id)
    if review.version != data["version"]:
        raise HTTPException(409, "记录已变更，请刷新")
    old = data["lead"]
    if {"need_human_review", "confidence_score"} & review.changes.keys():
        raise HTTPException(422, "不能修改系统评分和审核标志")
    try:
        lead = Lead.model_validate(
            {**old, **review.changes, "need_human_review": False}
        )
        if not lead.intent_reason or not lead.next_action:
            raise ValueError
        if (
            old["intent_level"] != lead.intent_level
            and "intent_reason" not in review.changes
        ):
            raise ValueError
        if review.verified_alias:
            if not lead.company_name or not lead.area:
                raise ValueError
            row = con.execute(
                "SELECT body FROM registry WHERE name=?", (lead.company_name,)
            ).fetchone()
            ent = (
                Enterprise.model_validate_json(row[0])
                if row
                else Enterprise(
                    name=lead.company_name,
                    area=lead.area,
                    industry=lead.industry or "",
                    source="人工核验 " + id,
                )
            )
            ent = Enterprise.model_validate(
                {
                    **ent.model_dump(),
                    "aliases": sorted(set(ent.aliases + [review.verified_alias])),
                }
            )
            con.execute(
                "INSERT OR REPLACE INTO registry VALUES(?,?)",
                (ent.name, ent.model_dump_json()),
            )
    except (ValueError, ValidationError):
        raise HTTPException(
            422, "请检查字段，改意向须填写依据，学习别名须核实全称和地区"
        )
    con.execute(
        "INSERT INTO history(id,version,reason,before,after) VALUES(?,?,?,?,?)",
        (id, review.version, review.reason, dump(old), lead.model_dump_json()),
    )
    body = {k: v for k, v in data.items() if k not in ("id", "version", "created")}
    body.pop("disposition", None)
    body["lead"] = lead.model_dump()
    con.execute(
        "UPDATE leads SET version=version+1,pending=0,body=? WHERE id=?",
        (dump(body), id),
    )
    return read(con, id)


@app.get("/leads/{id}/history")
def history(id: str):
    with db() as con:
        read(con, id)
        return [
            {
                **dict(r),
                "before": json.loads(r["before"]),
                "after": json.loads(r["after"]),
            }
            for r in con.execute(
                "SELECT * FROM history WHERE id=? ORDER BY version", (id,)
            )
        ]


WEB = Path(__file__).resolve().parents[1] / "web" / "dist"
if (WEB / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")


def summary(row):
    obj = json.loads(row[2])
    return dict(
        id=row[0],
        version=row[1],
        lead=obj["lead"],
        sample=obj.get("sample"),
        title=obj.get("title"),
        disposition=obj.get("disposition"),
        mentions=obj["company"]["mentions"],
        routes=obj["routes"],
        reasons=obj["review_reasons"],
    )


class Batch(BaseModel):
    versions: dict[str, int] = Field(min_length=1, max_length=100)
    review: Review


@app.post("/reviews/batch")
def batch(body: Batch):
    if body.review.verified_alias:
        raise HTTPException(422, "请逐条核实别名")
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        for id, v in body.versions.items():
            if not read(con, id)["lead"]["need_human_review"]:
                raise HTTPException(409, "包含已审核线索，请刷新")
            apply_review(con, id, body.review.model_copy(update={"version": v}))
    return {"count": len(body.versions)}


@app.get("/leads/{id}/audio")
def recording(id: str):
    # 仅演示库记录可按编号匹配指定目录，不接受用户传入路径。
    root = os.getenv("SDR_AUDIO_DIR")
    with db() as con:
        index = read(con, id).get("sample")
    if root and type(index) is int:
        for f in Path(root).rglob("*.mp3"):
            if f.name.startswith(f"[{index}]") and f.resolve().is_relative_to(
                Path(root).resolve()
            ):
                return FileResponse(
                    f, media_type="audio/mpeg", headers={"Cache-Control": "no-store"}
                )
    raise HTTPException(404, "没有关联录音")


@app.post("/leads/{id}/archive")
def archive(id: str, review: Review):
    if (
        review.reason not in ("售后分流", "无效通话")
        or review.changes
        or review.verified_alias
    ):
        raise HTTPException(422, "请指定非商机归档原因")
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        data = read(con, id)
        if review.version != data["version"] or not data["lead"]["need_human_review"]:
            raise HTTPException(409, "线索状态已变化，请刷新")
        body = {k: v for k, v in data.items() if k not in ("id", "version", "created")}
        body["disposition"] = review.reason
        body["lead"] = {
            **data["lead"],
            "intent_level": None,
            "need_human_review": False,
            "intent_reason": review.reason,
            "next_action": "转交客服" if review.reason == "售后分流" else "无需跟进",
        }
        con.execute(
            "INSERT INTO history(id,version,reason,before,after) VALUES(?,?,?,?,?)",
            (id, review.version, review.reason, dump(data["lead"]), dump(body["lead"])),
        )
        con.execute(
            "UPDATE leads SET version=version+1,pending=0,body=? WHERE id=?",
            (dump(body), id),
        )
        return read(con, id)
