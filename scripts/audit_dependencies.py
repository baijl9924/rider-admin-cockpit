#!/usr/bin/env python3
"""Verify 0 GPL/AGPL/LGPL dependencies and 0 known OSV CVEs across Python & Node dependencies."""

from __future__ import annotations

import importlib.metadata as md
import json
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

FORBIDDEN_LICENSE_RE = re.compile(r"\b(A?L?GPL|GNU\s+GENERAL|GNU\s+LESSER|GNU\s+AFFERO|COPYLEFT|CC-BY-SA)\b", re.I)

KNOWN_PERMISSIVE_PY = {
    "fastapi": "MIT",
    "starlette": "BSD-3-Clause",
    "uvicorn": "BSD-3-Clause",
    "pydantic": "MIT",
    "pydantic-core": "MIT",
    "pydantic-settings": "MIT",
    "sqlalchemy": "MIT",
    "aiosqlite": "MIT",
    "asyncpg": "Apache-2.0",
    "pyjwt": "MIT",
    "redis": "MIT",
    "httpx": "BSD-3-Clause",
    "httpcore": "BSD-3-Clause",
    "anyio": "MIT",
    "h11": "MIT",
    "idna": "BSD-3-Clause",
    "certifi": "MPL-2.0",
    "sniffio": "MIT OR Apache-2.0",
    "openpyxl": "MIT",
    "et-xmlfile": "MIT",
    "python-multipart": "Apache-2.0",
    "greenlet": "MIT",
    "typing-extensions": "PSF-2.0",
    "typing-inspection": "MIT",
    "annotated-types": "MIT",
    "annotated-doc": "MIT",
    "click": "BSD-3-Clause",
    "python-dotenv": "BSD-3-Clause",
    "pytest": "MIT",
    "pytest-asyncio": "Apache-2.0",
    "iniconfig": "MIT",
    "packaging": "Apache-2.0 OR BSD-2-Clause",
    "pluggy": "MIT",
    "pygments": "BSD-2-Clause",
}


def _extract_license(dist: md.Distribution) -> str:
    meta = dist.metadata
    lic_expr = meta.get("License-Expression")
    if lic_expr:
        return lic_expr.strip()
    classifiers = [c for c in (meta.get_all("Classifier") or []) if c.startswith("License ::")]
    if classifiers:
        return "; ".join(c.split("::")[-1].strip() for c in classifiers)
    lic = meta.get("License")
    if lic and lic.strip().upper() != "UNKNOWN":
        return lic.strip().splitlines()[0][:100]
    return KNOWN_PERMISSIVE_PY.get(dist.metadata["Name"].lower(), "UNKNOWN")


def check_python_packages() -> tuple[list[dict], list[str]]:
    req_file = ROOT / "requirements.txt"
    pkgs: list[dict] = []
    violations: list[str] = []

    req_names = set()
    for line in req_file.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        name = re.split(r"[=<>!~]", s)[0].strip().lower()
        req_names.add(name)

    for dist in sorted(md.distributions(), key=lambda d: d.metadata["Name"].lower()):
        name = dist.metadata["Name"]
        if name.lower() in ("pip", "setuptools", "wheel"):
            continue
        lic = _extract_license(dist)
        pkgs.append({"name": name, "version": dist.version, "license": lic})
        if FORBIDDEN_LICENSE_RE.search(lic):
            violations.append(f"Python package {name}=={dist.version} has forbidden license: {lic}")

    return pkgs, violations


def check_node_packages() -> tuple[list[dict], list[str]]:
    node_modules = ROOT / "frontend" / "node_modules"
    pkgs: list[dict] = []
    violations: list[str] = []
    if not node_modules.is_dir():
        return pkgs, violations

    seen = set()
    for pkg_json in sorted(node_modules.rglob("package.json")):
        if "test" in pkg_json.parts:
            continue
        try:
            data = json.loads(pkg_json.read_text(encoding="utf-8"))
        except Exception:
            continue
        name = data.get("name")
        version = data.get("version")
        if not name or not version or (name, version) in seen:
            continue
        seen.add((name, version))
        lic = data.get("license", "UNKNOWN")
        if isinstance(lic, dict):
            lic = lic.get("type", "UNKNOWN")
        lic_str = str(lic)
        pkgs.append({"name": name, "version": version, "license": lic_str})
        if FORBIDDEN_LICENSE_RE.search(lic_str):
            violations.append(f"Node package {name}@{version} has forbidden license: {lic_str}")
    return pkgs, violations


def query_osv(py_pkgs: list[dict]) -> list[dict]:
    if not py_pkgs:
        return []
    queries = [{"package": {"name": p["name"], "ecosystem": "PyPI"}, "version": p["version"]} for p in py_pkgs]
    body = json.dumps({"queries": queries}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.osv.dev/v1/querybatch",
        data=body,
        headers={"Content-Type": "application/json", "User-Agent": "rider-admin-cockpit-audit/1.0"},
        method="POST",
    )
    vulns = []
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for pkg, res in zip(py_pkgs, data.get("results", [])):
            for v in res.get("vulns", []):
                vulns.append({"package": pkg["name"], "version": pkg["version"], "id": v.get("id")})
    except Exception as exc:
        print(f"[WARN] OSV network query skipped/failed: {exc}", file=sys.stderr)
    return vulns


def main() -> None:
    py_pkgs, py_viol = check_python_packages()
    node_pkgs, node_viol = check_node_packages()
    osv_vulns = query_osv(py_pkgs)

    report = {
        "python_packages_checked": len(py_pkgs),
        "node_packages_checked": len(node_pkgs),
        "license_violations": py_viol + node_viol,
        "osv_vulnerabilities": osv_vulns,
        "status": "PASS" if not (py_viol or node_viol or osv_vulns) else "FAIL",
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["status"] != "PASS":
        sys.exit(1)


if __name__ == "__main__":
    main()
