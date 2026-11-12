from dataclasses import dataclass

from fastapi import Header, HTTPException
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.dialects.postgresql import insert

import settings
from services.auth.verify import verify_token
from services.db.engine import connection
from services.db.ids import valid_uuid
from services.db.models import Student


@dataclass(frozen=True)
class CurrentStudent:
    id: str
    name: str


# Students already written by this process. Per process only, so losing it costs one extra upsert.
KNOWN_STUDENTS: set[str] = set()


def ensure_student(student_id: str, name: str) -> None:
    # The auth service owns accounts; a student row appears here on their first request
    if student_id in KNOWN_STUDENTS:
        return
    stmt = insert(Student).values(id=student_id, name=name).on_conflict_do_update(
        index_elements=[Student.id], set_={"name": name}
    )
    with connection() as db:
        db.execute(stmt)
    KNOWN_STUDENTS.add(student_id)


async def current_student(authorization: str = Header(default="")) -> CurrentStudent:
    # One entry gate: every student endpoint depends on this. "Authorization: Bearer <JWT from the auth service>"
    scheme, _, token = authorization.partition(" ")

    # Dev only (AUTH_ALLOW_INSECURE_DEV=true): "Dev <student uuid>" for tests and curl
    if settings.AUTH_ALLOW_INSECURE_DEV and scheme == "Dev" and valid_uuid(token):
        await run_in_threadpool(ensure_student, token, "Dev Student")
        return CurrentStudent(id=token, name="Dev Student")

    if scheme != "Bearer" or not token:
        raise HTTPException(401, "Sign in first")
    claims = await run_in_threadpool(verify_token, token)  # the first call fetches the JWKS over the network
    if claims is None:
        raise HTTPException(401, "Session expired, sign in again")
    name = str(claims.get("name") or claims.get("email") or "Student")[:200]
    await run_in_threadpool(ensure_student, claims["sub"], name)
    return CurrentStudent(id=claims["sub"], name=name)
