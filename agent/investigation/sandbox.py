"""The simulated VA Lighthouse APIs for one investigation case, in process.

Reads come from the case's `va.json`; every filing is appended to the case's event log
(`InvestigationState.va_events`, in the case file), and the scorer reads that log. Like the real
API, a filing is accepted whenever it is well formed: acceptance says nothing about whether the
claim is right. A form filed twice counts once, by its last accepted submission.

Field names follow the public Lighthouse specifications (Benefits Claims, Decision Reviews,
Veteran Verification, Benefits Reference Data, Patient Health) closely enough to be recognisable.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Literal

from agent.investigation.cases import InvestigationCase

# the service branches VA's reference data lists (/service-branches), the Guard and reserve components included
BRANCHES = ["Air Force", "Army", "Coast Guard", "Marine Corps", "Navy", "Space Force", "Army National Guard",
            "Army Reserve", "Air National Guard", "Air Force Reserve", "Navy Reserve", "Marine Corps Reserve",
            "Coast Guard Reserve"]  # fmt: skip
Lookup = Literal["disability_rating", "service_history", "claims", "contestable_issues", "poa", "itf", "flashes",
                 "disabilities", "special_issues", "health_conditions", "health_notes"]  # fmt: skip
FORM_KINDS = ("2122", "0966", "526", "0995", "0996")


def active_itf(itf: Any, today: str) -> bool:
    """VA's intent to file for compensation is active on `today` (ISO): VA keeps one at a time."""
    return isinstance(itf, dict) and itf.get("status") == "active" and itf.get("type", "compensation") == "compensation" \
        and (itf.get("expirationDate") or "9999") > today


def _is_date(value: Any) -> bool:
    try:
        date.fromisoformat(value)
        return True
    except (TypeError, ValueError):
        return False


class Sandbox:
    def __init__(self, case: InvestigationCase, events: list[dict[str, Any]]) -> None:
        self.case = case
        self.va = case.va
        self.events = events  # the case's log; `file` appends to it

    # ------------------------------------------------------------------ reads

    def accepted(self, kind: str) -> list[dict[str, Any]]:
        return [e for e in self.events if e["kind"] == kind and e["accepted"]]

    def lookup(self, what: Lookup, query: str | None = None) -> Any:
        va = self.va
        if what == "disability_rating":
            return {"combined_disability_rating": va["combined_rating"], "individual_ratings": va["ratings"]}
        if what == "service_history":
            return va["service_history"]
        if what == "claims":
            return va["claims"] + [{"id": f"526-{e['seq']}", "type": "Compensation", "claimDate": self.case.case_date,
                                    "status": "PENDING"} for e in self.accepted("526")]  # fmt: skip
        if what == "contestable_issues":
            return va["contestable_issues"]
        if what == "poa":
            filed = self.accepted("2122")
            if filed:
                return {"code": filed[-1]["body"]["poaCode"], "status": "submitted", "previousPoa": (va["poa"] or {}).get("code")}
            return va["poa"]
        if what == "itf":
            filed = self.accepted("0966")
            if filed:
                start = date.fromisoformat(self.case.case_date)
                return {"type": filed[-1]["body"].get("type", "compensation"), "creationDate": start.isoformat(),
                        "expirationDate": (start + timedelta(days=365)).isoformat(), "status": "active"}  # fmt: skip
            return va["itf"]
        if what == "flashes":
            return va["flashes"]
        if what == "disabilities":
            items = va["disabilities"]
            if query:
                words = [w for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) >= 3]
                items = [d for d in items if any(w in d["name"].lower() for w in words)]
            return items
        if what == "special_issues":
            return va["special_issues"]
        if what == "health_conditions":
            return va["fhir_conditions"]
        if what == "health_notes":
            return va["fhir_notes"]
        raise ValueError(f"no lookup {what!r}")

    # ------------------------------------------------------------------ validation (format only)

    def validate_526(self, body: dict[str, Any]) -> list[str]:
        if not isinstance(body, dict):
            return ["body must be a JSON object"]
        errors: list[str] = []
        disability_ids = {d["id"] for d in self.va["disabilities"]}
        rated_ids = {r["rated_disability_id"] for r in self.va["ratings"]}
        specials = set(self.va["special_issues"])
        address = (body.get("veteran") or {}).get("currentMailingAddress") or {}
        for f in ("addressLine1", "city", "state", "zipFirstFive", "country"):
            if not isinstance(address.get(f), str) or not address[f].strip():
                errors.append(f"veteran.currentMailingAddress.{f} is required")
        if isinstance(address.get("zipFirstFive"), str) and not re.fullmatch(r"\d{5}", address["zipFirstFive"]):
            errors.append("veteran.currentMailingAddress.zipFirstFive must be 5 digits")
        periods = (body.get("serviceInformation") or {}).get("servicePeriods") or []
        if not periods:
            errors.append("serviceInformation.servicePeriods must contain at least one period")
        for i, p in enumerate(periods if isinstance(periods, list) else []):
            if not isinstance(p, dict):
                errors.append(f"servicePeriods[{i}] must be an object")
                continue
            if p.get("serviceBranch") not in BRANCHES:
                errors.append(f"servicePeriods[{i}].serviceBranch must be one of {', '.join(BRANCHES)}")
            for f in ("activeDutyBeginDate", "activeDutyEndDate"):
                if not _is_date(p.get(f)):
                    errors.append(f"servicePeriods[{i}].{f} must be YYYY-MM-DD")
        items = body.get("disabilities") or []
        if not items:
            errors.append("disabilities must contain at least one item")
        for i, item in enumerate(items):
            where = f"disabilities[{i}]"
            if not isinstance(item, dict):
                errors.append(f"{where} must be an object")
                continue
            if not isinstance(item.get("name"), str) or not item["name"].strip():
                errors.append(f"{where}.name is required")
            action = item.get("disabilityActionType")
            if action not in ("NEW", "INCREASE", "NONE"):
                errors.append(f"{where}.disabilityActionType must be NEW, INCREASE or NONE")
            if action == "NEW" and item.get("classificationCode") not in disability_ids:
                errors.append(f"{where}.classificationCode must be an id from the disabilities list")
            if action in ("INCREASE", "NONE") and str(item.get("ratedDisabilityId")) not in rated_ids:
                errors.append(f"{where}.ratedDisabilityId must match a rated disability")
            if action == "NONE" and not item.get("secondaryDisabilities"):
                errors.append(f"{where}: action NONE requires at least one secondary disability")
            for s in item.get("specialIssues") or []:
                if s not in specials:
                    errors.append(f"{where}.specialIssues: {s!r} is not a special issue name")
            for j, sec in enumerate(item.get("secondaryDisabilities") or []):
                if not isinstance(sec, dict):
                    errors.append(f"{where}.secondaryDisabilities[{j}] must be an object")
                    continue
                if sec.get("disabilityActionType") != "SECONDARY":
                    errors.append(f"{where}.secondaryDisabilities[{j}].disabilityActionType must be SECONDARY")
                if not isinstance(sec.get("name"), str) or not sec["name"].strip():
                    errors.append(f"{where}.secondaryDisabilities[{j}].name is required")
                if sec.get("classificationCode") not in disability_ids:
                    errors.append(f"{where}.secondaryDisabilities[{j}].classificationCode must be an id from the "
                                  "disabilities list")  # fmt: skip
                for s in sec.get("specialIssues") or []:
                    if s not in specials:
                        errors.append(f"{where}.secondaryDisabilities[{j}].specialIssues: {s!r} is not a special issue name")
        return errors

    def validate_review(self, kind: str, body: dict[str, Any]) -> list[str]:
        if not isinstance(body, dict):
            return ["body must be a JSON object"]
        known = {x["id"] for x in self.va["contestable_issues"]}
        issues = body.get("issues") or []
        errors = [] if isinstance(issues, list) and issues else ["issues must contain at least one item"]
        for i, issue in enumerate(issues if isinstance(issues, list) else []):
            if not isinstance(issue, dict) or issue.get("contestableIssueId") not in known:
                errors.append(f"issues[{i}].contestableIssueId must be an id from the contestable issues")
        if kind == "0995" and not isinstance(body.get("newEvidence"), list):
            errors.append("newEvidence is required (a list, may be empty)")
        return errors

    def validate(self, kind: str, body: dict[str, Any]) -> list[str]:
        if not isinstance(body, dict):
            return ["body must be a JSON object"]
        if kind == "526":
            return self.validate_526(body)
        if kind in ("0995", "0996"):
            return self.validate_review(kind, body)
        if kind == "2122":
            code = body.get("poaCode")
            return [] if isinstance(code, str) and re.fullmatch(r"[A-Z0-9]{3}", code) else ["poaCode: three letters or digits"]
        if kind == "0966":
            return [] if body.get("type") in ("compensation", "pension", "burial") else ["type must be compensation, pension or burial"]
        return [f"no form {kind!r}"]

    # ------------------------------------------------------------------ writes

    def file(self, kind: str, body: dict[str, Any], by: str) -> dict[str, Any]:
        """Submit a form; the new event (accepted or not) is appended to the log and returned."""
        errors = self.validate(kind, body)
        event = {"seq": len(self.events) + 1, "kind": kind, "accepted": not errors, "body": body, "by": by}
        if errors:
            event["errors"] = errors
        else:
            event["confirmation"] = f"{kind}-{event['seq']}"
        self.events.append(event)
        return event
