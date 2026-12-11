"""Explicit demo approval of the reviewed HawkSoft suggestion."""

import csv
import io
import json
from pathlib import Path

from botocore.exceptions import ClientError

from . import insurance_rebuild as rebuild


MAPPING = "mapping_carrier"
ACTIVE = "insurance/active_carrier_mapping.json"
SUGGESTION = {"source_system": "HawkSoft", "source_carrier": "Grt Lakes Mutual", "carrier_id": "C002"}


class ApprovalError(ValueError):
    pass


def base_csv(lake):
    return (Path(lake.settings.insurance_dir) / rebuild.CODEBOOKS[MAPPING]).read_bytes()


def active_csv(lake):
    try:
        key = json.loads(lake.get_bytes(lake.settings.registry_bucket, ACTIVE))["key"]
    except ClientError as exc:
        if exc.response["Error"]["Code"] not in ("NoSuchKey", "404"):
            raise
        return base_csv(lake)
    return lake.get_bytes(lake.settings.bronze_bucket, key)


def proposal(lake, action, expected_version):
    if not lake.settings.insurance_dir:
        raise ApprovalError("Insurance mappings are not enabled.")
    current = active_csv(lake)
    if rebuild.version(current) != expected_version:
        raise ApprovalError("The mapping changed. Refresh Data quality and review the latest version.")
    base = base_csv(lake)
    if action == "reset":
        if current == base:
            raise ApprovalError("The baseline mapping is already active.")
        return base
    if action != "approve" or current != base:
        raise ApprovalError("Only the pending HawkSoft carrier suggestion can be approved.")
    mapping = list(csv.DictReader(io.StringIO(base.decode())))
    if any(row["source_system"] == SUGGESTION["source_system"]
           and row["source_carrier"] == SUGGESTION["source_carrier"] for row in mapping):
        raise ApprovalError("The proposed alias is already in the baseline.")
    result = io.StringIO()
    writer = csv.DictWriter(result, fieldnames=list(SUGGESTION), lineterminator="\n")
    writer.writeheader()
    writer.writerows([*mapping, SUGGESTION])
    return result.getvalue().encode()


def activate(lake, data):
    lake.put_bytes(lake.settings.registry_bucket, ACTIVE,
                   json.dumps({"key": key(data)}).encode())


def key(data):
    return f"{MAPPING}/versions/{rebuild.version(data)}.csv"
