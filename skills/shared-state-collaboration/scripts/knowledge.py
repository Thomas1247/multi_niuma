"""Offline department knowledge catalogs with review-gated immutable local releases."""
import argparse
import hashlib
import json
import re
import sqlite3
import sys
import unicodedata
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

SKILL_ROOT = Path(__file__).resolve().parents[1]
DEPARTMENTS = ("coordination", "planning", "hr", "archive", "verification",
               "engineering", "research", "writing")
CARD_FIELDS = {"schema_version", "id", "version", "department", "title", "summary",
               "content", "tags", "applies_to", "not_for", "evidence_type",
               "visibility", "sources", "downloads"}
EVIDENCE_KINDS = {"design", "literature", "local-tested"}
VISIBILITIES = {"reusable", "project"}
REVIEW_CRITERIA = {"source", "applicability", "counterexample", "sanitization"}


class KnowledgeError(ValueError):
    """Invalid, unauditable, or incompatible local knowledge state."""


def _canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def _sha(content):
    return hashlib.sha256(content).hexdigest()


def _text(value, name, *, maximum=20000):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise KnowledgeError(f"{name} must be non-empty text of at most {maximum} characters")
    return value.strip()


def validate_card(card):
    if not isinstance(card, dict) or set(card) != CARD_FIELDS:
        raise KnowledgeError(f"Knowledge card fields must be exactly: {sorted(CARD_FIELDS)}")
    if type(card["schema_version"]) is not int or card["schema_version"] != 1:
        raise KnowledgeError("Only knowledge card schema_version 1 is supported")
    if card["department"] not in DEPARTMENTS:
        raise KnowledgeError("Unknown department")
    for key in ("id", "version"):
        if not isinstance(card[key], str) or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,95}", card[key]):
            raise KnowledgeError(f"Invalid {key}; use a lowercase stable identifier/version")
    if not re.fullmatch(r"0|[1-9][0-9]*\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", card["version"]):
        raise KnowledgeError("Knowledge versions must use numeric MAJOR.MINOR.PATCH")
    for key in ("title", "summary", "content"):
        _text(card[key], key)
    if card["evidence_type"] not in EVIDENCE_KINDS or card["visibility"] not in VISIBILITIES:
        raise KnowledgeError("Unknown evidence_type or visibility")
    for key in ("tags", "applies_to", "not_for"):
        values = card[key]
        if (not isinstance(values, list) or not values
                or any(not isinstance(item, str) for item in values)
                or len(set(values)) != len(values)):
            raise KnowledgeError(f"{key} must be a non-empty list of unique strings")
        for item in values:
            _text(item, f"{key} item", maximum=1000)
    if not isinstance(card["sources"], list) or not card["sources"]:
        raise KnowledgeError("Every reusable card needs at least one auditable source")
    for source in card["sources"]:
        required_source = {"title", "url", "locator"}
        allowed_source = required_source | {"snapshot_path", "snapshot_sha256"}
        if not isinstance(source, dict) or not required_source <= set(source) or not set(source) <= allowed_source:
            raise KnowledgeError("Sources require title, url and locator; bundled snapshots may add path and SHA-256")
        if ("snapshot_path" in source) != ("snapshot_sha256" in source):
            raise KnowledgeError("Bundled source-card path and hash must be supplied together")
        if "snapshot_sha256" in source and (not isinstance(source["snapshot_sha256"], str)
                or not re.fullmatch(r"[0-9a-f]{64}", source["snapshot_sha256"])):
            raise KnowledgeError("Bundled source-card snapshot needs a lowercase SHA-256")
        if "snapshot_path" in source and (not isinstance(source["snapshot_path"], str)
                or Path(source["snapshot_path"]).is_absolute() or ".." not in Path(source["snapshot_path"]).parts):
            raise KnowledgeError("Bundled source-card path must be relative")
        _text(source["title"], "source title", maximum=500)
        _text(source["locator"], "source locator", maximum=1000)
        parts = urlsplit(_text(source["url"], "source URL", maximum=3000))
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
            raise KnowledgeError("Source links must be credential-free HTTPS URLs")
    if not isinstance(card["downloads"], list):
        raise KnowledgeError("downloads must be a list")
    for download in card["downloads"]:
        if not isinstance(download, dict) or set(download) != {"title", "url", "purpose", "size", "license_status", "sha256"}:
            raise KnowledgeError("Downloads require title, url, purpose, size, license_status and sha256")
        for key in ("title", "purpose", "size", "license_status"):
            _text(download[key], f"download {key}", maximum=1000)
        parts = urlsplit(_text(download["url"], "download URL", maximum=3000))
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
            raise KnowledgeError("Manual download links must be credential-free HTTPS URLs")
        digest = download["sha256"]
        if digest is not None and (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)):
            raise KnowledgeError("Downloaded resource hash must be a lowercase SHA-256 or null")
    return card


def _check_reference_card(card_path, card):
    skill_root = SKILL_ROOT.resolve()
    for source in card["sources"]:
        # Bundled catalogs pin the exact source-card snapshot as well as its public source URL.
        if "snapshot_path" in source:
            path = (card_path.parent / source.get("snapshot_path", "")).resolve()
            if not path.is_relative_to(skill_root) or not path.is_file() or path.is_symlink():
                raise KnowledgeError("Bundled source-card path is missing or escapes the Skill")
            if _sha(path.read_bytes()) != source.get("snapshot_sha256"):
                raise KnowledgeError("Bundled source-card snapshot hash mismatch")


def load_catalog(index_path):
    index_path = Path(index_path).resolve()
    skill_root = SKILL_ROOT.resolve()
    if not index_path.is_relative_to(skill_root) or index_path.is_symlink() or not index_path.is_file():
        raise KnowledgeError("Catalog index must be a regular file inside this Skill")
    try:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise KnowledgeError(f"Cannot read catalog index: {error}") from error
    if (not isinstance(index, dict) or set(index) != {"schema_version", "department", "package_version", "cards"}
            or type(index["schema_version"]) is not int or index["schema_version"] != 1
            or index["department"] not in DEPARTMENTS or index["package_version"] != "1.0.0"
            or not isinstance(index["cards"], list) or not index["cards"]):
        raise KnowledgeError("Invalid knowledge catalog index schema or metadata")
    records, seen = [], set()
    for item in index["cards"]:
        if not isinstance(item, dict) or set(item) != {"id", "version", "path", "sha256"}:
            raise KnowledgeError("Catalog entries require exactly id, version, path and sha256")
        relative = Path(item["path"])
        if relative.is_absolute() or ".." in relative.parts:
            raise KnowledgeError("Catalog card paths must stay within their knowledge directory")
        path = (index_path.parent / relative).resolve()
        if not path.is_relative_to(index_path.parent.resolve()) or path.is_symlink() or not path.is_file():
            raise KnowledgeError("Catalog card path is missing or escapes its index")
        raw = path.read_bytes()
        if not isinstance(item["sha256"], str) or _sha(raw) != item["sha256"]:
            raise KnowledgeError(f"Catalog card hash mismatch: {item['path']}")
        try:
            card = validate_card(json.loads(raw.decode("utf-8")))
        except (UnicodeError, json.JSONDecodeError) as error:
            raise KnowledgeError(f"Invalid card JSON: {error}") from error
        _check_reference_card(path, card)
        if (card["department"] != index["department"] or card["id"] != item["id"]
                or card["version"] != item["version"] or (card["id"], card["version"]) in seen):
            raise KnowledgeError("Catalog and knowledge-card identities disagree or repeat")
        seen.add((card["id"], card["version"]))
        records.append({"card": card, "sha256": item["sha256"],
                        "origin": {"kind": "bundled", "department": index["department"],
                                   "package_version": index["package_version"],
                                   "path": path.relative_to(skill_root).as_posix(),
                                   "index_sha256": _sha(index_path.read_bytes())}})
    return records


def department_package_status():
    """Report optional workflow/case packages installed beside core catalogs."""
    base = SKILL_ROOT / "departments"
    if base.is_symlink():
        raise KnowledgeError("Skill departments directory must not be a symbolic link")
    installed = []
    if base.exists() and not base.is_dir():
        raise KnowledgeError("Skill departments path is not a directory")
    for department in DEPARTMENTS:
        department_root = base / department
        extension_files = (department_root / "errata.json",
                           department_root / "releases" / "1.0.0" / "workflow.md",
                           department_root / "releases" / "1.0.0" / "cases.md")
        present = [path.exists() or path.is_symlink() for path in extension_files]
        if not any(present):
            continue
        if not all(present) or any(path.is_symlink() or not path.is_file()
                                   for path in extension_files):
            raise KnowledgeError(f"Department extension package is incomplete: {department}")
        try:
            errata = json.loads(extension_files[0].read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise KnowledgeError(f"Cannot read department errata snapshot: {department}: {error}") from error
        if (not isinstance(errata, dict) or errata.get("package") != department
                or errata.get("version") != "1.0.0"):
            raise KnowledgeError(f"Department errata snapshot identity is invalid: {department}")
        installed.append(department)
    return {"installed": sorted(installed),
            "missing": sorted(set(DEPARTMENTS) - set(installed))}


def load_bundled():
    base = SKILL_ROOT / "departments"
    records = []
    for department in DEPARTMENTS:
        release = base / department / "releases" / "1.0.0"
        manifest_path = release / "package.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as error:
            raise KnowledgeError(f"Cannot read department package manifest: {department}: {error}") from error
        catalog = manifest.get("knowledge_catalog") if isinstance(manifest, dict) else None
        if (manifest.get("department") != department or manifest.get("package_version") != "1.0.0"
                or not isinstance(catalog, dict)
                or set(catalog) != {"path", "sha256", "cards"}
                or catalog["path"] != "knowledge/index.json"
                or type(catalog["cards"]) is not int or catalog["cards"] < 1
                or "knowledge/index.json" not in manifest.get("references", [])
                or "knowledge/core.json" not in manifest.get("references", [])):
            raise KnowledgeError(f"Department package does not bind its knowledge catalog: {department}")
        index = release / catalog["path"]
        if _sha(index.read_bytes()) != catalog["sha256"]:
            raise KnowledgeError(f"Department package knowledge-index hash mismatch: {department}")
        department_records = load_catalog(index)
        if len(department_records) != catalog["cards"]:
            raise KnowledgeError(f"Department package knowledge-card count mismatch: {department}")
        records.extend(department_records)
    return records


class KnowledgeStore:
    def __init__(self, root):
        self.root = Path(root).expanduser().resolve()
        self.database = self.root / "knowledge.sqlite3"
        if not self.database.is_file() or self.database.is_symlink():
            raise KnowledgeError("Knowledge store must be initialized and its database must be a regular file")
        self._check_schema()

    @classmethod
    def init(cls, root):
        root = Path(root).expanduser().resolve()
        if (root == SKILL_ROOT or root in SKILL_ROOT.parents or SKILL_ROOT in root.parents
                or root.exists()):
            raise KnowledgeError("Choose a new empty local path outside the installed Skill")
        root.parent.mkdir(parents=True, exist_ok=True)
        root.mkdir()
        try:
            connection = sqlite3.connect(root / "knowledge.sqlite3")
            try:
                connection.execute("PRAGMA user_version=1")
                connection.executescript("""
                    CREATE TABLE candidates (
                        sha256 TEXT PRIMARY KEY, card_json BLOB NOT NULL, created_at TEXT NOT NULL
                    );
                    CREATE TABLE reviews (
                        sha256 TEXT PRIMARY KEY, candidate_sha256 TEXT NOT NULL,
                        review_json BLOB NOT NULL, created_at TEXT NOT NULL
                    );
                    CREATE TABLE publications (
                        department TEXT NOT NULL, card_id TEXT NOT NULL, version TEXT NOT NULL,
                        candidate_sha256 TEXT NOT NULL, review_sha256 TEXT NOT NULL,
                        card_json BLOB NOT NULL, created_at TEXT NOT NULL,
                        PRIMARY KEY (department, card_id, version)
                    );
                """)
                connection.commit()
            finally:
                connection.close()
        except BaseException:
            if (root / "knowledge.sqlite3").exists():
                (root / "knowledge.sqlite3").unlink()
            root.rmdir()
            raise
        return cls(root)

    def _connect(self, readonly=False):
        if readonly:
            connection = sqlite3.connect(f"file:{self.database.as_posix()}?mode=ro", uri=True)
        else:
            connection = sqlite3.connect(self.database)
        connection.row_factory = sqlite3.Row
        return connection

    def _check_schema(self):
        try:
            with closing(self._connect(readonly=True)) as connection:
                version = connection.execute("PRAGMA user_version").fetchone()[0]
        except sqlite3.Error as error:
            raise KnowledgeError(f"Cannot read local knowledge database: {error}") from error
        if version != 1:
            raise KnowledgeError("Unknown knowledge schema: database is read-only; no migration is provided")

    def propose(self, card):
        encoded = _canonical(validate_card(json.loads(_canonical(card))))
        digest = _sha(encoded)
        with closing(self._connect()) as connection:
            self._check_connection(connection)
            connection.execute("INSERT OR IGNORE INTO candidates VALUES (?, ?, datetime('now'))",
                               (digest, encoded))
            row = connection.execute("SELECT card_json FROM candidates WHERE sha256=?", (digest,)).fetchone()
            if row is None or _sha(bytes(row["card_json"])) != digest:
                raise KnowledgeError("Candidate content-address integrity failure")
            connection.commit()
        return digest

    def _check_connection(self, connection):
        if connection.execute("PRAGMA user_version").fetchone()[0] != 1:
            raise KnowledgeError("Unknown knowledge schema; writes are disabled")

    def review(self, candidate_sha256, record):
        with closing(self._connect()) as connection:
            self._check_connection(connection)
            row = connection.execute("SELECT card_json FROM candidates WHERE sha256=?", (candidate_sha256,)).fetchone()
            if row is None or _sha(bytes(row["card_json"])) != candidate_sha256:
                raise KnowledgeError("Candidate is missing or its content hash does not match")
            card = validate_card(json.loads(bytes(row["card_json"]).decode("utf-8")))
            if not isinstance(record, dict) or set(record) != {"reviewer", "checks"}:
                raise KnowledgeError("Review requires exactly reviewer and checks")
            reviewer = _text(record["reviewer"], "reviewer", maximum=300)
            checks = record["checks"]
            required = set(REVIEW_CRITERIA)
            if card["evidence_type"] == "local-tested":
                required.add("local_test")
            if (not isinstance(checks, list) or len(checks) != len(required)
                    or {item.get("criterion") for item in checks if isinstance(item, dict)} != required):
                raise KnowledgeError(f"Review must cover exactly: {sorted(required)}")
            frozen_checks, statuses = [], []
            for item in checks:
                if not isinstance(item, dict) or set(item) != {"criterion", "passed", "summary", "evidence"}:
                    raise KnowledgeError("Review checks require criterion, passed, summary and evidence")
                if type(item["passed"]) is not bool or not isinstance(item["evidence"], list) or not item["evidence"]:
                    raise KnowledgeError("Every review check needs an explicit boolean result and frozen evidence")
                frozen_evidence = []
                for proof in item["evidence"]:
                    if not isinstance(proof, dict) or set(proof) != {"path", "sha256"}:
                        raise KnowledgeError("Review evidence requires a file path and expected SHA-256")
                    path = Path(proof["path"]).expanduser()
                    if not path.is_file() or path.is_symlink():
                        raise KnowledgeError("Review evidence must be an existing regular, non-symlink file")
                    raw = path.read_bytes()
                    actual = _sha(raw)
                    if actual != proof["sha256"]:
                        raise KnowledgeError("Review evidence SHA-256 does not match its actual bytes")
                    evidence_dir = self.root / "evidence"
                    evidence_dir.mkdir(exist_ok=True)
                    evidence_path = evidence_dir / actual
                    if evidence_path.exists() and _sha(evidence_path.read_bytes()) != actual:
                        raise KnowledgeError("Content-addressed evidence blob is damaged")
                    if not evidence_path.exists():
                        evidence_path.write_bytes(raw)
                    frozen_evidence.append({"sha256": actual, "blob": f"evidence/{actual}"})
                frozen_checks.append({"criterion": item["criterion"], "passed": item["passed"],
                                      "summary": _text(item["summary"], "review summary", maximum=2000),
                                      "evidence": frozen_evidence})
                statuses.append(item["passed"])
            value = {"candidate_sha256": candidate_sha256, "reviewer": reviewer,
                     "checks": sorted(frozen_checks, key=lambda item: item["criterion"])}
            encoded = _canonical(value)
            review_sha256 = _sha(encoded)
            connection.execute("INSERT OR IGNORE INTO reviews VALUES (?, ?, ?, datetime('now'))",
                               (review_sha256, candidate_sha256, encoded))
            connection.commit()
        return review_sha256

    def publish(self, review_sha256, *, confirmed=False):
        if confirmed is not True:
            raise KnowledgeError("Publication requires explicit --confirm")
        with closing(self._connect()) as connection:
            self._check_connection(connection)
            row = connection.execute("""SELECT r.review_json, c.card_json
                FROM reviews r JOIN candidates c ON c.sha256=r.candidate_sha256
                WHERE r.sha256=? AND c.sha256=r.candidate_sha256""", (review_sha256,)).fetchone()
            if row is None:
                raise KnowledgeError("Review or reviewed candidate does not exist")
            review_bytes, card_bytes = bytes(row["review_json"]), bytes(row["card_json"])
            if _sha(review_bytes) != review_sha256:
                raise KnowledgeError("Review content-address integrity failure")
            review = json.loads(review_bytes.decode("utf-8"))
            if review.get("candidate_sha256") != _sha(card_bytes):
                raise KnowledgeError("Review is bound to a different candidate")
            if any(not item["passed"] for item in review["checks"]):
                raise KnowledgeError("A failed review cannot be published")
            for item in review["checks"]:
                for proof in item["evidence"]:
                    path = self.root / proof["blob"]
                    if path.is_symlink() or not path.is_file() or _sha(path.read_bytes()) != proof["sha256"]:
                        raise KnowledgeError("Frozen review evidence is missing or has changed")
            card = validate_card(json.loads(card_bytes.decode("utf-8")))
            if card["visibility"] != "reusable":
                raise KnowledgeError("Project-scoped knowledge cannot be released; create a sanitized reusable candidate")
            if card["evidence_type"] == "local-tested" and "local_test" not in {item["criterion"] for item in review["checks"]}:
                raise KnowledgeError("local-tested knowledge needs a separate actual-check record")
            existing = connection.execute("""SELECT candidate_sha256, review_sha256, card_json
                FROM publications WHERE department=? AND card_id=? AND version=?""",
                (card["department"], card["id"], card["version"])).fetchone()
            if existing:
                if (existing["candidate_sha256"] == _sha(card_bytes)
                        and existing["review_sha256"] == review_sha256
                        and bytes(existing["card_json"]) == card_bytes):
                    return {"card": card, "sha256": _sha(card_bytes), "review_sha256": review_sha256,
                            "idempotent": True}
                raise KnowledgeError("Published card identity/version is immutable; publish a new version")
            connection.execute("INSERT INTO publications VALUES (?, ?, ?, ?, ?, ?, datetime('now'))",
                               (card["department"], card["id"], card["version"], _sha(card_bytes),
                                review_sha256, card_bytes))
            connection.commit()
        return {"card": card, "sha256": _sha(card_bytes), "review_sha256": review_sha256,
                "idempotent": False}

    def published(self, department=None):
        integrity = self.check()
        if not integrity["ok"]:
            raise KnowledgeError("Knowledge store integrity check failed: " + "; ".join(integrity["issues"]))
        with closing(self._connect(readonly=True)) as connection:
            self._check_connection(connection)
            query = "SELECT * FROM publications"
            parameters = ()
            if department is not None:
                if department not in DEPARTMENTS:
                    raise KnowledgeError("Unknown department")
                query += " WHERE department=?"
                parameters = (department,)
            rows = connection.execute(query, parameters).fetchall()
        result = []
        for row in rows:
            raw = bytes(row["card_json"])
            if _sha(raw) != row["candidate_sha256"]:
                raise KnowledgeError("Published knowledge content hash mismatch")
            review = self._review(row["review_sha256"])
            if review["candidate_sha256"] != row["candidate_sha256"]:
                raise KnowledgeError("Published review does not match its card")
            result.append({"card": validate_card(json.loads(raw.decode("utf-8"))),
                           "sha256": row["candidate_sha256"], "review_sha256": row["review_sha256"],
                           "origin": {"kind": "local-published", "department": row["department"],
                                      "scope": "local-store"}})
        return sorted(result, key=lambda item: (item["card"]["department"], item["card"]["id"],
                                                 tuple(map(int, item["card"]["version"].split(".")))))

    def _review(self, review_sha256):
        with closing(self._connect(readonly=True)) as connection:
            row = connection.execute("SELECT review_json FROM reviews WHERE sha256=?", (review_sha256,)).fetchone()
        if row is None or _sha(bytes(row["review_json"])) != review_sha256:
            raise KnowledgeError("Review content-address integrity failure")
        return json.loads(bytes(row["review_json"]).decode("utf-8"))

    def check(self):
        issues = []
        try:
            with closing(self._connect(readonly=True)) as connection:
                if connection.execute("PRAGMA user_version").fetchone()[0] != 1:
                    raise KnowledgeError("Unknown knowledge schema")
                if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise KnowledgeError("SQLite page-integrity check failed")
                for table in ("candidates", "reviews", "publications"):
                    for row in connection.execute(f"SELECT * FROM {table}").fetchall():
                        if table == "candidates":
                            raw, digest = bytes(row["card_json"]), row["sha256"]
                        elif table == "reviews":
                            raw, digest = bytes(row["review_json"]), row["sha256"]
                            review = json.loads(raw.decode("utf-8"))
                            if review["candidate_sha256"] != row["candidate_sha256"]:
                                raise KnowledgeError("Review/candidate reference mismatch")
                        else:
                            raw, digest = bytes(row["card_json"]), row["candidate_sha256"]
                            if _sha(raw) != row["candidate_sha256"]:
                                raise KnowledgeError("Publication/candidate reference mismatch")
                            review = self._review(row["review_sha256"])
                            if review["candidate_sha256"] != digest:
                                raise KnowledgeError("Publication/review reference mismatch")
                        if _sha(raw) != digest:
                            raise KnowledgeError(f"{table} content hash mismatch")
                for path in (self.root / "evidence").glob("*") if (self.root / "evidence").exists() else ():
                    if path.is_symlink() or not path.is_file() or _sha(path.read_bytes()) != path.name:
                        raise KnowledgeError("Frozen evidence blob mismatch")
                return {"ok": True, "issues": [], "counts": {
                    table: connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                    for table in ("candidates", "reviews", "publications")}}
        except (KnowledgeError, sqlite3.Error, OSError, ValueError, TypeError, KeyError) as error:
            issues.append(str(error))
            return {"ok": False, "issues": issues}


def _terms(query):
    normalized = unicodedata.normalize("NFKC", _text(query, "query", maximum=1000)).casefold()
    return normalized.split()


def search(query, *, department=None, store=None):
    if department is not None and department not in DEPARTMENTS:
        raise KnowledgeError("Unknown department")
    terms = _terms(query)
    records = load_bundled()
    local_records = store.published(department) if store is not None else []
    available = {record["card"]["department"] for record in records}
    local_departments = {record["card"]["department"] for record in local_records}
    if department is not None and department not in available and department not in local_departments:
        raise KnowledgeError(f"Department package {department} is not installed")
    if department is None and not records and not local_records:
        raise KnowledgeError("No department knowledge packages are installed")
    records += local_records
    matches = []
    for record in records:
        card = record["card"]
        if department is not None and card["department"] != department:
            continue
        haystack = unicodedata.normalize("NFKC", " ".join(
            [card["id"], card["department"], card["title"], card["summary"], card["content"]]
            + card["tags"] + card["applies_to"] + card["not_for"])).casefold()
        if all(term in haystack for term in terms):
            matches.append(record)
    unique = {}
    for record in matches:
        card = record["card"]
        key = (card["department"], card["id"], card["version"])
        if key in unique and unique[key]["sha256"] != record["sha256"]:
            raise KnowledgeError("A local publication conflicts with the immutable bundled card version")
        unique[key] = unique.get(key, record)
    return [unique[key] for key in sorted(unique)]


def _json_file(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise KnowledgeError(f"Cannot read JSON file: {error}") from error


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    initialize = sub.add_parser("init", help="create a new local private knowledge store")
    initialize.add_argument("--store", required=True, type=Path)
    propose = sub.add_parser("propose", help="add an unpublished knowledge candidate")
    propose.add_argument("--store", required=True, type=Path)
    propose.add_argument("--file", required=True, type=Path)
    review = sub.add_parser("review", help="record criteria and freeze their evidence files")
    review.add_argument("--store", required=True, type=Path)
    review.add_argument("--candidate", required=True)
    review.add_argument("--file", required=True, type=Path)
    publish_parser = sub.add_parser("publish", help="explicitly release a reviewed reusable card")
    publish_parser.add_argument("--store", required=True, type=Path)
    publish_parser.add_argument("--review", required=True)
    publish_parser.add_argument("--confirm", action="store_true")
    query = sub.add_parser("search", help="read-only literal all-terms search")
    query.add_argument("--query", required=True)
    query.add_argument("--department", choices=DEPARTMENTS)
    query.add_argument("--store", type=Path)
    validate = sub.add_parser("validate", help="verify installed department packages and local evidence")
    validate.add_argument("--store", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            store = KnowledgeStore.init(args.store)
            result = {"ok": True, "store": store.root.as_posix(), "database": store.database.name}
        elif args.command == "propose":
            result = {"candidate_sha256": KnowledgeStore(args.store).propose(_json_file(args.file))}
        elif args.command == "review":
            result = {"review_sha256": KnowledgeStore(args.store).review(args.candidate, _json_file(args.file))}
        elif args.command == "publish":
            result = KnowledgeStore(args.store).publish(args.review, confirmed=args.confirm)
        elif args.command == "search":
            store = KnowledgeStore(args.store) if args.store else None
            result = {"matches": search(args.query, department=args.department, store=store),
                      "department_packs": department_package_status()}
        else:
            records = load_bundled()
            result = {"ok": True, "bundled_cards": len(records),
                      "departments": sorted({record["card"]["department"] for record in records}),
                      "department_packs": department_package_status()}
            if args.store:
                local = KnowledgeStore(args.store).check()
                result["local_store"] = local
                result["ok"] = result["ok"] and local["ok"]
        print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
        return 0 if result.get("ok", True) else 1
    except (KnowledgeError, OSError, sqlite3.Error, ValueError) as error:
        print(f"knowledge: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
