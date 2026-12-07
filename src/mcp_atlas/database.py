"""Read-only access to the Atlas query database."""
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .config import normalize


def connect_readonly(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    return db


class Atlas:
    """Expose fixed queries individually rather than forwarding SQL from clients."""

    def __init__(self, path):
        self.path = Path(path).resolve()
        with closing(connect_readonly(self.path)) as db:
            if db.execute("PRAGMA user_version").fetchone()[0] != 1:
                raise ValueError("Unsupported Atlas database schema")
            self.metadata = {row[0]: json.loads(row[1]) for row in db.execute("SELECT key,value FROM metadata")}
            self.fts5 = bool(self.metadata["fts5"])
            if self.fts5:
                try:
                    db.execute("SELECT 1 FROM tool_search LIMIT 1").fetchone()
                except sqlite3.OperationalError as exc:
                    if "no such module" not in str(exc):
                        raise
                    self.fts5 = False

    @property
    def version(self):
        return self.metadata["dataset_version"]

    def candidates(self, filters, terms=()):
        """Limit candidates with fixed facet queries and bound lexical inputs.

        Case-folded substring matching keeps the index useful for CJK and
        supports SQLite builds without FTS5. The FTS branch adds prefix recall.
        """
        clauses, params = [], []
        for key, value in filters.items():
            if value is None:
                continue
            if key == "category":
                clauses.append("t.base_category=?")
                params.append(value)
            elif key == "pricing":
                clauses.append("t.pricing_status=?")
                params.append(value)
            elif key in {"connection", "auth"}:
                if key == "auth" and value == "recorded":
                    clauses.append("t.auth_status IN ('recorded','conditional_no_auth','no_auth')")
                else:
                    clauses.append("EXISTS (SELECT 1 FROM facets f WHERE f.tool_id=t.id AND f.kind=? AND f.value=?)")
                    params.extend((key, value))
            else:
                raise ValueError("Unknown internal filter")
        if terms:
            words = list(dict.fromkeys(terms))
            fragments = ["instr(t.search_name,?)>0 OR instr(t.search_body,?)>0" for _ in words]
            search_params = [term for term in words for _ in range(2)]
            if self.fts5:
                # Quote each token in the FTS expression as a term, not an operator.
                safe_terms = ['"' + word.replace('"', '""') + '"*' for word in words if any(ch.isalnum() for ch in word)]
                if safe_terms:
                    fragments.append("t.id IN (SELECT tool_id FROM tool_search WHERE tool_search MATCH ?)")
                    search_params.append(" OR ".join(safe_terms))
            clauses.append("(" + " OR ".join(fragments) + ")")
            params.extend(search_params)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        with closing(connect_readonly(self.path)) as db:
            return [dict(row) for row in db.execute(
                "SELECT t.search_name,t.search_body,t.details FROM tools t" + where, params)]

    def resolve(self, tool_id=None, name=None):
        """Prefer exact formal names, then exact aliases, and preserve ambiguity."""
        with closing(connect_readonly(self.path)) as db:
            if tool_id is not None:
                hit = db.execute("SELECT details FROM tools WHERE id=?", (tool_id,)).fetchone()
                if hit is None:
                    return []
                item = json.loads(hit[0])
                if name and normalize(name) not in {normalize(x) for x in [item["name"], *item["aliases"]]}:
                    return []
                return [item]
            key = normalize(name)
            formal = [json.loads(r[0]) for r in db.execute(
                "SELECT details FROM tools WHERE name_key=? ORDER BY id", (key,))]
            if formal:
                return formal
            possible = db.execute(
                "SELECT details FROM tools WHERE instr(search_name,?)>0 ORDER BY name_key,id", (key,))
            result = []
            for row in possible:
                item = json.loads(row[0])
                if key in {normalize(alias) for alias in item["aliases"]}:
                    result.append(item)
            return result

    def sources_for(self, ids):
        if not ids:
            return {}
        bindings = ",".join("?" for _ in ids)
        collected = {key: [] for key in ids}
        with closing(connect_readonly(self.path)) as db:
            for row in db.execute(
                f"SELECT tool_id,payload FROM tool_sources WHERE tool_id IN ({bindings}) ORDER BY platform,url", ids
            ):
                collected[row[0]].append(json.loads(row[1]))
        return collected
