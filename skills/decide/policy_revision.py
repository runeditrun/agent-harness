"""The owner-bound proposal shared by a scheduled report and its decision ledger."""

import re


def valid_binding(binding):
    if not isinstance(binding, dict) or set(binding) != {
        "business_id", "owner_id", "based_on", "document", "document_sha256"
    }:
        return False
    for field in ("business_id", "owner_id"):
        value = binding[field]
        if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,199}", value):
            return False
    base = binding["based_on"]
    document = binding["document"]
    return (
        (base is None or type(base) is int and 1 <= base <= 2**53 - 1)
        and isinstance(document, dict)
        and isinstance(document.get("rules"), list)
        and isinstance(document.get("schema"), str)
        and isinstance(document.get("catalogue"), str)
        and isinstance(binding["document_sha256"], str)
        and re.fullmatch(r"[0-9a-f]{64}", binding["document_sha256"]) is not None
    )
