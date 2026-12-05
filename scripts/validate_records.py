#!/usr/bin/env python3
"""Read-only configuration and normalized literature-delivery record checks."""

import argparse
from collections import Counter
from datetime import date, datetime
import json
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


STATUSES = {
    "not_opened", "captcha_ready", "submitted", "already_consulted",
    "prior_submitted_user_reported", "failed_captcha",
    "journal_daily_limit_reached", "pending_journal_daily_limit",
    "daily_limit_reached", "pending_daily_limit", "uncertain",
    "skipped_no_delivery", "not_found", "prepare_error", "metadata_conflict",
}
ATTEMPT_STATUSES = {
    "submitted", "already_consulted", "failed_captcha",
    "journal_daily_limit_reached", "daily_limit_reached", "uncertain",
}
IDENTITY_FIELDS = ("year", "title", "version", "venue")


class InvalidRecord(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise InvalidRecord(message)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def email(value):
    require(isinstance(value, str) and re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value),
            "A valid recipient email is required in every queue entry")
    return value.strip().lower()


def doi(value):
    if value is None or value == "":
        return None
    require(isinstance(value, str), "DOI must be a string or null")
    normalized = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", value.strip(), flags=re.I)
    return normalized.lower()


def timestamp(value, label):
    require(isinstance(value, str), f"{label}: missing ISO timestamp")
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise InvalidRecord(f"{label}: invalid ISO timestamp") from exc
    require(stamp.tzinfo is not None and stamp.utcoffset() is not None,
            f"{label}: timezone is required")
    return stamp


def explicit_consulted(text):
    if not isinstance(text, str):
        return False
    excluded = ("咨询提交成功", "本日最大数量", "今天的咨询次数", "达到最大",
                "验证码", "失败", "错误", "不正确", "超时")
    return not any(word in text for word in excluded) and re.search(
        r"已经?咨询过?|已(?:经)?提交过|重复咨询|重复提交|已(?:经)?向.{0,12}咨询过",
        text,
    ) is not None


def check_profile(profile):
    require(profile.get("schema_version") == 1, "Unsupported config schema_version")
    require(profile.get("edition") in {"public", "private"}, "Invalid edition")
    if profile.get("default_email") is not None:
        email(profile["default_email"])
    try:
        zone = ZoneInfo(profile["timezone"])
    except (KeyError, TypeError, ZoneInfoNotFoundError) as exc:
        raise InvalidRecord("Unknown timezone; install tzdata if the host lacks IANA data") from exc
    cap = profile.get("max_submissions_per_paper_per_day")
    prep = profile.get("parallel_preparation_limit")
    require(type(cap) is int and cap >= 1, "Daily submission limit must be a positive integer")
    require(type(prep) is int and prep >= 1, "Preparation limit must be a positive integer")
    require(type(profile.get("submission_concurrency")) is int
            and profile["submission_concurrency"] == 1,
            "This workflow requires serialized submissions")
    require(type(profile.get("pilot_first_for_batch")) is bool, "Pilot setting must be boolean")
    return zone, cap


def check_manifest(data, profile, allow_partial=False):
    zone, cap = check_profile(profile)
    require(data.get("schema_version") == 1, "Unsupported record schema_version")
    require(data.get("timezone") == profile["timezone"], "Record/config timezone mismatch")
    try:
        run_date = date.fromisoformat(data["run_date"])
    except (KeyError, TypeError, ValueError) as exc:
        raise InvalidRecord("run_date must be an ISO date") from exc
    require(isinstance(data.get("queue"), list) and isinstance(data.get("records"), list),
            "queue and records must be arrays")
    queue = {}
    identities = set()
    for item in data["queue"]:
        require(isinstance(item, dict), "Queue entry must be an object")
        ident = item.get("id")
        require(isinstance(ident, str) and ident.strip(), "Queue ID is required")
        require(ident not in queue, f"{ident}: duplicate queue ID")
        require(type(item.get("year")) is int, f"{ident}: year must be an integer")
        for field in ("title", "version", "venue"):
            require(isinstance(item.get(field), str) and item[field].strip(),
                    f"{ident}: missing {field}")
        recipient = email(item.get("email"))
        normalized_doi = doi(item.get("doi"))
        if normalized_doi:
            bibliographic_key = ("doi", normalized_doi)
        else:
            require(isinstance(item.get("authors"), str) and item["authors"].strip(),
                    f"{ident}: authors required to disambiguate a paper without DOI")
            bibliographic_key = ("metadata", item["title"].strip().casefold(), item["year"],
                                 item["venue"].strip().casefold(), item["authors"].strip().casefold())
        identity = (bibliographic_key, item["version"].strip().casefold(), recipient)
        require(identity not in identities, f"{ident}: duplicate paper/version/recipient")
        identities.add(identity)
        queue[ident] = item
    records = {}
    for record in data["records"]:
        require(isinstance(record, dict), "Record must be an object")
        ident = record.get("id")
        require(isinstance(ident, str), "Record ID is required")
        require(ident in queue and ident not in records, f"{ident}: unknown or duplicate record ID")
        original = queue[ident]
        for field in IDENTITY_FIELDS:
            require(record.get(field) == original[field], f"{ident}: identity changed: {field}")
        if original.get("authors") is not None:
            require(record.get("authors") == original["authors"], f"{ident}: authors changed")
        require(doi(record.get("doi")) == doi(original.get("doi")), f"{ident}: DOI changed")
        recipient = email(record.get("email"))
        require(recipient == email(original["email"]), f"{ident}: recipient changed")
        status = record.get("status")
        require(status in STATUSES, f"{ident}: invalid status")
        require(type(record.get("form_opened_today")) is bool, f"{ident}: explicit open flag required")
        require(record.get("pdf_received") is False,
                f"{ident}: application-only manifest requires pdf_received=false; PDF audit is separate")
        attempts = record.get("attempts")
        require(isinstance(attempts, list), f"{ident}: attempts must be an array")
        require(type(record.get("submission_count")) is int
                and record["submission_count"] == len(attempts) <= cap,
                f"{ident}: count mismatch or daily cap exceeded")
        require(not attempts or record["form_opened_today"], f"{ident}: submitted without opening")
        previous = None
        for number, attempt in enumerate(attempts, 1):
            require(isinstance(attempt, dict), f"{ident}: attempt must be an object")
            require(attempt.get("attempt") == number, f"{ident}: attempt sequence mismatch")
            require(attempt.get("status") in ATTEMPT_STATUSES, f"{ident}: invalid attempt status")
            stamp = timestamp(attempt.get("submitted_at"), ident)
            require(stamp.astimezone(zone).date() == run_date, f"{ident}: attempt outside run date")
            require(previous is None or stamp >= previous, f"{ident}: attempt timestamps reversed")
            require(number == len(attempts) or attempt["status"] == "failed_captcha",
                    f"{ident}: retried after success, quota, already-consulted or unknown result")
            observed = timestamp(attempt.get("observed_at"), ident + " receipt")
            require(observed >= stamp, f"{ident}: receipt precedes click")
            require(isinstance(attempt.get("site_confirmation"), str)
                    and attempt["site_confirmation"].strip(), f"{ident}: missing attempt receipt")
            text = attempt["site_confirmation"]
            if "咨询提交成功" in text:
                require(attempt["status"] in {"submitted", "uncertain"},
                        f"{ident}: successful text conflicts with attempt status")
            if "今天的咨询次数已达到最大" in text:
                require(attempt["status"] == "daily_limit_reached",
                        f"{ident}: global quota text conflicts with attempt status")
            if "该刊文章" in text and "本日最大数量" in text:
                require(attempt["status"] == "journal_daily_limit_reached",
                        f"{ident}: journal quota text conflicts with attempt status")
            if attempt["status"] == "already_consulted":
                require(explicit_consulted(text), f"{ident}: attempt lacks already-consulted receipt")
            captcha = attempt.get("captcha")
            require(isinstance(captcha, dict), f"{ident}: missing captcha revision evidence")
            require(type(captcha.get("image_revision")) is int and captcha["image_revision"] >= 1,
                    f"{ident}: invalid captcha image revision")
            require(timestamp(captcha.get("captured_at"), ident + " captcha") <= stamp,
                    f"{ident}: captcha was captured after submission")
            if attempt["status"] == "failed_captcha":
                require("验证码" in attempt["site_confirmation"]
                        and "不正确" in attempt["site_confirmation"],
                        f"{ident}: missing explicit captcha failure text")
            previous = stamp
        if status == "not_opened":
            require(not record["form_opened_today"], f"{ident}: not_opened with open flag")
        if status == "captcha_ready":
            require(record["form_opened_today"], f"{ident}: ready without open form")
            require(len(attempts) < cap, f"{ident}: ready after exhausting daily cap")
        if status in {"not_opened", "captcha_ready", "skipped_no_delivery", "not_found",
                      "prepare_error", "metadata_conflict", "prior_submitted_user_reported"}:
            require(all(a["status"] == "failed_captcha" for a in attempts),
                    f"{ident}: current status conflicts with terminal attempt")
        if status == "submitted":
            require(attempts and attempts[-1]["status"] == "submitted",
                    f"{ident}: missing successful actual attempt")
            text = record.get("site_confirmation") or ""
            require("咨询提交成功" in text and recipient in text.lower(),
                    f"{ident}: incomplete success receipt")
            require(email(record.get("confirmation_email")) == recipient,
                    f"{ident}: confirmation email mismatch")
            require(timestamp(record.get("submitted_at"), ident + " success")
                    == timestamp(attempts[-1]["submitted_at"], ident), f"{ident}: success time mismatch")
            last_text = attempts[-1]["site_confirmation"]
            require("咨询提交成功" in last_text and recipient in last_text.lower(),
                    f"{ident}: last attempt lacks matching success receipt")
        if status == "failed_captcha":
            require(len(attempts) == cap and all(a["status"] == "failed_captcha" for a in attempts),
                    f"{ident}: captcha terminal status before cap or inconsistent outcomes")
        if status in {"daily_limit_reached", "journal_daily_limit_reached"}:
            require(attempts and attempts[-1]["status"] == status, f"{ident}: missing quota attempt")
            text = record.get("site_confirmation") or ""
            last_text = attempts[-1]["site_confirmation"]
            keywords = (("今天的咨询次数已达到最大",) if status == "daily_limit_reached"
                        else ("该刊文章", "本日最大数量"))
            require(all(k in text and k in last_text for k in keywords),
                    f"{ident}: missing quota receipt text")
        if status == "uncertain":
            require(attempts and attempts[-1]["status"] == "uncertain",
                    f"{ident}: uncertain requires the unresolved actual attempt")
        if status == "already_consulted" and attempts:
            require(attempts[-1]["status"] == "already_consulted",
                    f"{ident}: consulted status conflicts with latest attempt")
        if status == "already_consulted":
            text = record.get("site_confirmation") or ""
            require(explicit_consulted(text),
                    f"{ident}: explicit already-consulted website receipt required")
        if status in {"already_consulted", "prior_submitted_user_reported", "uncertain",
                      "skipped_no_delivery", "not_found", "prepare_error", "metadata_conflict"}:
            require(isinstance(record.get("evidence"), str) and record["evidence"].strip(),
                    f"{ident}: missing evidence")
        records[ident] = record
    if not allow_partial:
        require(set(queue) == set(records), "Final records do not cover every queue ID")
    for ident, record in records.items():
        status = record["status"]
        if status not in {"pending_daily_limit", "pending_journal_daily_limit"}:
            continue
        source = records.get(record.get("quota_source_id"))
        expected = ("daily_limit_reached" if status == "pending_daily_limit"
                    else "journal_daily_limit_reached")
        require(source is not None and source["status"] == expected, f"{ident}: invalid quota source")
        require(email(record["email"]) == email(source["email"]),
                f"{ident}: quota source has a different recipient")
        if status == "pending_journal_daily_limit":
            require(record["venue"].strip().casefold() == source["venue"].strip().casefold(),
                    f"{ident}: quota source is a different journal")
        require(all(a["status"] == "failed_captcha" for a in record["attempts"]),
                f"{ident}: derived pause overwrote terminal/uncertain attempt")
        require(len(record["attempts"]) < cap, f"{ident}: derived pause concealed exhausted cap")
    global_limits = [r for r in records.values() if r["status"] == "daily_limit_reached"]
    if global_limits:
        stop_time = min(timestamp(r["attempts"][-1]["observed_at"], r["id"])
                        for r in global_limits)
        require(all(timestamp(a["submitted_at"], r["id"]) <= stop_time
                    for r in records.values() for a in r["attempts"]),
                "A new submission was started after the global quota was observed")
    for source in records.values():
        if source["status"] != "journal_daily_limit_reached":
            continue
        stop_time = timestamp(source["attempts"][-1]["observed_at"], source["id"])
        venue = source["venue"].strip().casefold()
        recipient = email(source["email"])
        require(all(timestamp(a["submitted_at"], r["id"]) <= stop_time
                    for r in records.values()
                    if r["venue"].strip().casefold() == venue and email(r["email"]) == recipient
                    for a in r["attempts"]),
                "A new submission for the same journal started after its quota was observed")
    timeline = sorted(
        (timestamp(a["submitted_at"], r["id"]),
         timestamp(a["observed_at"], r["id"]), r["id"])
        for r in records.values() for a in r["attempts"]
    )
    require(all(before[1] <= after[0] for before, after in zip(timeline, timeline[1:])),
            "Submission intervals overlap despite serialized-submission configuration")
    if profile["pilot_first_for_batch"] and len(queue) > 1 and timeline:
        pilot_id = data.get("pilot_id")
        require(pilot_id in records, "A submitted batch requires an explicit pilot_id record")
        other_attempts = [(r, a) for r in records.values() if r["id"] != pilot_id
                          for a in r["attempts"]]
        if other_attempts:
            pilot = records[pilot_id]
            require(pilot["status"] == "submitted", "Batch started without successful pilot")
            success_time = timestamp(pilot["attempts"][-1]["observed_at"], pilot_id)
            require(all(timestamp(a["submitted_at"], r["id"]) >= success_time
                        for r, a in other_attempts),
                    "Batch submission preceded the successful pilot receipt")
    return {
        "queue_count": len(queue),
        "record_count": len(records),
        "missing_count": len(queue) - len(records),
        "status_counts": dict(Counter(r["status"] for r in records.values())),
        "actual_submission_paper_count": sum(bool(r["attempts"]) for r in records.values()),
        "actual_submission_count": sum(len(r["attempts"]) for r in records.values()),
        "form_opened_count": sum(r["form_opened_today"] for r in records.values()),
        "not_opened_count": sum(not r["form_opened_today"] for r in records.values()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path,
                        default=Path(__file__).resolve().parents[1] / "config.json")
    parser.add_argument("--records", type=Path)
    parser.add_argument("--allow-partial", action="store_true")
    args = parser.parse_args()
    try:
        profile = read_json(args.profile)
        check_profile(profile)
        result = {"valid": True, "edition": profile["edition"],
                  "default_email_configured": profile.get("default_email") is not None}
        if args.records:
            result.update(check_manifest(read_json(args.records), profile, args.allow_partial))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (InvalidRecord, OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
