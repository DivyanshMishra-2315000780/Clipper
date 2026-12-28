"""Rules shared by routing preview, admission and the final send checks."""

from datetime import UTC, datetime, time, timedelta
from hashlib import sha256
import json
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import text


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Rules(Model):
    mode: Literal["manual", "approval", "policy"] = "manual"
    niches: list[str] = []
    languages: list[str] = []
    creators: list[str] = []
    sources: list[str] = []
    brand: str = ""
    preset: str = ""
    audience: str = ""
    weekdays: list[int] = list(range(7))
    slots: list[time] = []
    quiet: tuple[time, time] | None = None
    daily_cap: int = Field(3, ge=1, le=100)
    spacing_minutes: int = Field(30, ge=1, le=1440)
    grace_minutes: int = Field(15, ge=0, le=1440)
    priority: int = Field(0, ge=0, le=100)
    min_seconds: int = Field(1, ge=1)
    max_seconds: int = Field(180, ge=1, le=43200)
    min_score: int = Field(80, ge=0, le=100)
    daily_budget_micros: int = Field(0, ge=0, le=10**12)
    repetition_days: int = Field(30, ge=1, le=365)
    require_commercial: bool = True

    @model_validator(mode="after")
    def validate_windows(self):
        if (
            not self.weekdays
            or set(self.weekdays) - set(range(7))
            or len(set(self.slots)) != len(self.slots)
            or len(self.slots) > 100
            or self.max_seconds < self.min_seconds
            or any(t.tzinfo or t.second or t.microsecond for t in [*self.slots, *(self.quiet or [])])
            or self.quiet
            and self.quiet[0] == self.quiet[1]
        ):
            raise ValueError("Invalid windows or duration")
        if self.mode == "policy" and not (self.sources and self.niches and self.slots):
            raise ValueError("Automation requires explicit sources, niches and slots")
        return self


class Rights(Model):
    owner: str = Field(min_length=1)
    evidence: str = Field(min_length=1)
    commercial: bool
    derivatives: bool
    platforms: list[str]
    territory: str
    attribution: str = ""
    expires: AwareDatetime
    modifications: list[str]


class Metadata(Model):
    title: str = Field(min_length=1, max_length=100, pattern=r"^[^<>]+$")
    description: str = Field(max_length=5000, pattern=r"^[^<>]*$")
    language: str
    niche: str
    creator: str
    style: str
    seconds: float = Field(gt=0, allow_inf_nan=False)
    score: int = Field(ge=0, le=100)
    made_for_kids: bool
    synthetic: bool
    topic: str = ""
    cost_micros: int = Field(0, ge=0, le=10**12)


def zone(name):
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("Select an IANA timezone") from None


def in_quiet(t, quiet):
    if not quiet:
        return False
    start, end = quiet
    return start <= t < end if start < end else t >= start or t < end


def week(now: datetime, timezone: str, rules: Rules):
    tz = zone(timezone)
    start = now.astimezone(tz).date()
    for i in range(7):
        day = start + timedelta(days=i)
        if day.weekday() not in rules.weekdays:
            continue
        for slot in sorted(rules.slots):
            local = datetime.combine(day, slot, tz).replace(fold=0)
            instant = local.astimezone(UTC)
            if instant >= now and instant.astimezone(tz) == local and not in_quiet(slot, rules.quiet):
                yield instant


def window_reason(due, timezone, rules):
    local = due.astimezone(zone(timezone))
    if local.weekday() not in rules.weekdays or in_quiet(local.time(), rules.quiet):
        return "Outside posting days or in quiet hours"
    if rules.slots and (local.fold or local.time().replace(second=0, microsecond=0) not in rules.slots):
        return "Outside posting slots"
    return None


def approval(row):
    values = [
        row[k]
        for k in (
            "account_id",
            "asset_id",
            "fingerprint",
            "metadata",
            "rights",
            "visibility",
            "rule_version",
            "grant_id",
            "cost_micros",
        )
    ]
    values.append(row["due_at"].astimezone(UTC).isoformat())
    return sha256(json.dumps(values, sort_keys=True, default=str).encode()).hexdigest()


def reasons(row, now, sending=False):
    rule = Rules.model_validate(row["rules"])
    meta = Metadata.model_validate(row["metadata"])
    rights = Rights.model_validate(row["rights"])
    due = row["due_at"]
    checks = [
        (row["paused"] or row["stopped"] or row["project_stopped"], "Publishing is paused"),
        (
            row["state"] != "connected"
            or not row["grant_id"]
            or row["grant_id"] != row["current_grant"]
            or (row["provider"] == "youtube" and row["subject"] != row["external_id"])
            or row["revoked_at"]
            or not row["has_secret"],
            "Reconnect this account",
        ),
        (
            row["provider"] != "youtube"
            or not {
                "https://www.googleapis.com/auth/youtube.upload",
                "https://www.googleapis.com/auth/youtube.readonly",
            }.issubset(row["scopes"] or []),
            "Upload permission unavailable",
        ),
        (row["rule_version"] != row["current_version"], "Rules changed after approval"),
        (
            row["license_revoked"] or min(rights.expires, row["expires_at"]) <= max(now, due),
            "License expired or revoked",
        ),
        (
            not rights.derivatives
            or (rule.require_commercial and not rights.commercial)
            or row["provider"] not in rights.platforms
            or rights.territory != "worldwide",
            "License excludes this use",
        ),
        (rights.attribution not in meta.description, "Required attribution is missing"),
        (
            not row["ready"] or not row["qc"] or meta.score < rule.min_score,
            "Processing or quality check incomplete",
        ),
        (row["visibility"] != "private", "Only private transfers supported"),
        (not rule.min_seconds <= meta.seconds <= rule.max_seconds, "Duration outside account limits"),
        (row["cost_micros"] > rule.daily_budget_micros, "Account budget exceeded"),
        (rule.preset and meta.style != rule.preset, "Editing preset mismatch"),
        (len(meta.description.encode()) > 5000, "Description too long"),
    ]
    for allowed, value, label in [
        (rule.niches, meta.niche, "Niche"),
        (rule.languages, meta.language, "Language"),
        (rule.creators, meta.creator, "Creator"),
        (rule.sources, row["source_ref"], "Source"),
    ]:
        checks.append((allowed and value not in allowed, label + " outside routing rules"))
    if sending:
        checks.extend(
            [
                (due > now, "Scheduled time has not arrived"),
                (
                    row["status"] == "claimed"
                    and row["attempt"] <= 1
                    and now > due + timedelta(minutes=rule.grace_minutes),
                    "Late slot requires review",
                ),
                (
                    approval(row) != row["approval_hash"]
                    or not row["approval_until"]
                    or row["approval_until"] <= now,
                    "Approval expired or changed",
                ),
                (in_quiet(now.astimezone(zone(row["timezone"])).time(), rule.quiet), "Quiet hours"),
            ]
        )
    window = window_reason(due, row["timezone"], rule)
    return [label for failed, label in checks if failed] + ([window] if window else [])


def collisions(conn, row, exclude=None):
    rules = Rules.model_validate(row["rules"])
    tz = zone(row["timezone"])
    day = row["due_at"].astimezone(tz).date()
    start = datetime.combine(day, time.min, tz)
    end = start + timedelta(days=1)
    hits = conn.execute(
        text("""
        SELECT j.account_id, j.due_at, d.cost_micros, d.asset_id, a.metadata->>'topic' AS topic
        FROM workflow_jobs j JOIN deliveries d ON j.id=d.id JOIN distribution_assets a ON a.id=d.asset_id
        WHERE j.status NOT IN ('cancelled','draft','failed','dead_letter') AND j.id IS DISTINCT FROM :exclude
          AND (j.account_id=:account OR d.asset_id=:asset OR
               (a.metadata->>'topic'<>'' AND lower(a.metadata->>'topic')=lower(:topic)))
        AND (d.asset_id=:asset OR j.due_at BETWEEN :low AND :high)
    """),
        dict(
            exclude=exclude,
            account=row["account_id"],
            asset=row["asset_id"],
            topic=row["metadata"].get("topic", ""),
            low=start - timedelta(days=rules.repetition_days),
            high=end + timedelta(days=rules.repetition_days),
        ),
    ).all()
    issues = []
    if any(r.asset_id == row["asset_id"] for r in hits):
        issues.append("Duplicate content fingerprint across destinations")
    topic = row["metadata"].get("topic", "").casefold()
    if topic and any(
        (r.topic or "").casefold() == topic
        and abs(r.due_at - row["due_at"]) < timedelta(days=rules.repetition_days)
        for r in hits
    ):
        issues.append("Repeated topic needs review")
    own = [r for r in hits if r.account_id == row["account_id"]]
    if any(abs(row["due_at"] - r.due_at) < timedelta(minutes=rules.spacing_minutes) for r in own):
        issues.append("Posting slots overlap")
    daily = [r for r in own if start <= r.due_at < end]
    if len(daily) >= rules.daily_cap:
        issues.append("Daily limit reached")
    if sum(r.cost_micros for r in daily) + row["cost_micros"] > rules.daily_budget_micros:
        issues.append("Daily budget exceeded")
    return issues
