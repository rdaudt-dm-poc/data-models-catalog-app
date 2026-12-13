"""Edit operations of the ERD editor, on {repo-relative path: file text} mappings.

apply_edit() takes the model files and one edit and returns only the paths that
change (text for a written file, None for a deleted one). It touches no disk and
no git. Names and descriptions are data: they are stored verbatim, and whether
they are acceptable is decided only by tools.validate.model_errors. An edit is
refused when the model folder it changes has a problem it did not have before.
"""

import copy
import hashlib
import re
import threading

import yaml

from tools import yamlio
from tools.layout import MANIFEST, file_stem, is_manifest, model_dir, platform_of, table_files
from tools.platforms import load_platforms
from tools.validate import model_errors

TABLE_FIELDS = {"description", "owner", "logical_name", "schema", "name"}
COLUMN_FIELDS = {"name", "type", "nullable", "description", "logical_name", "classification", "pk"}
RELATIONSHIP_FIELDS = {"to", "columns", "cardinality", "identifying"}


class EditError(Exception):
    """The message is safe to show to the user."""


class _Dumper(yaml.SafeDumper):
    """safe_dump, with multi-line strings as `|` blocks and 100 columns: the style of the model files."""


_Dumper.add_representer(str, lambda dumper, value: dumper.represent_scalar(
    "tag:yaml.org,2002:str", value, style="|" if "\n" in value else None))


def dump(data: dict, like: str | None) -> str:
    """The file text of data, with the line ending of `like` (LF when there is none)."""
    text = yaml.dump(data, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=100)
    return text.replace("\n", "\r\n") if like and "\r\n" in like else text


def _snake(text: str) -> str:
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", str(text))
    text = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", text)
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_").lower() or "x"


def _load(text: str):
    try:
        return yamlio.load(text)
    except yaml.YAMLError:
        return None


def _need(edit: dict, *keys: str):
    missing = [key for key in keys if key not in edit]
    if missing:
        raise EditError(f"{edit.get('op')}: missing {', '.join(missing)}")
    return [edit[key] for key in keys]


def _fields(edit: dict, allowed: set[str]) -> dict:
    (fields,) = _need(edit, "fields")
    if not isinstance(fields, dict):
        raise EditError(f"{edit['op']}: fields must be a mapping")
    unknown = sorted(set(fields) - allowed)
    if unknown:
        raise EditError(f"{edit['op']}: cannot change {', '.join(unknown)}")
    return fields


def _put_after(data: dict, after: str, key: str, value) -> None:
    """Set data[key]; a new key goes right after `after`, keeping the file's key order."""
    if key in data or after not in data:
        data[key] = value
        return
    items = list(data.items())
    data.clear()
    for k, v in items:
        data[k] = v
        if k == after:
            data[key] = value


def _set_logical(data: dict, after: str, name) -> None:
    if name:
        _put_after(data, after, "logical", {"name": name})
    else:
        data.pop("logical", None)


MAX_STEM = 150  # longest file name (without .yaml) an edit may create
_NOT_IN_FILE_NAMES = set('/\\<>:"|?*')
_DEVICE_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def _safe_stem(stem: str) -> str:
    """The stem, when every common file system (Windows included) accepts it as a file name."""
    if (not stem.strip() or stem.startswith(".") or stem.endswith((".", " ")) or len(stem) > MAX_STEM
            or any(c in _NOT_IN_FILE_NAMES or ord(c) < 32 or ord(c) == 127 for c in stem)
            or stem.split(".")[0].strip().upper() in _DEVICE_NAMES):
        raise EditError(f"{stem!r} cannot be used in a file name")
    return stem


def _refuse_case_clash(m: "_Folder", new: str, own: str | None = None) -> None:
    """Refuse a new file path that only the letter case tells apart from another file of the folder.

    On Windows and macOS the two are the same file: writing one would overwrite the other.
    """
    if own is not None and new.casefold() == own.casefold():
        raise EditError(f"{own} and {new} differ only in letter case: change the letter case in two steps "
                        "(rename the table to another name first, then to the new letter case)")
    for path in m.before:
        if path != own and path.casefold() == new.casefold():
            raise EditError(f"a table file with the same name in a different letter case already exists: {path}")


class _Folder:
    """The files of one model folder, parsed, with the edit applied to copies."""

    def __init__(self, files: dict[str, str], folder: str):
        self.files = files
        self.folder = folder
        self.platform = platform_of(f"{folder}/{MANIFEST}")
        self.before = {p: t for p, t in files.items() if model_dir(p) == folder}
        self.old = {p: _load(t) for p, t in self.before.items()}
        self.data = {p: copy.deepcopy(d) for p, d in self.old.items() if isinstance(d, dict)}
        self.manifest_path = f"{folder}/{MANIFEST}"
        self.overrides: dict[str, str] = {}
        self.moved: dict[str, str] = {}  # new path -> old path
        self.platforms = None

    def tables(self) -> dict[str, dict]:
        return {p: d for p, d in self.data.items()
                if not is_manifest(p) and d.get("id") and isinstance(d.get("attributes"), list)}

    def manifest(self) -> dict:
        data = self.data.get(self.manifest_path)
        if data is None:
            raise EditError(f"{self.folder} has no {MANIFEST}")
        return data

    def prefix(self) -> str:
        return self.manifest()["prefix"]

    def platform_def(self):
        if self.platforms is None:
            self.platforms = load_platforms()
        if self.platform not in self.platforms:
            raise EditError(f"{self.platform} is not a known platform")
        return self.platforms[self.platform]

    def table(self, ident: str) -> tuple[str, dict]:
        for path, data in self.tables().items():
            if data["id"] == ident:
                return path, data
        raise EditError(f"no table or view {ident} in {self.folder}")

    def column(self, ident: str) -> tuple[str, dict, dict]:
        for path, data in self.tables().items():
            for attribute in data["attributes"]:
                if attribute.get("id") == ident:
                    return path, data, attribute
        raise EditError(f"no column {ident} in {self.folder}")

    def relationship(self, ident: str) -> tuple[str, dict, dict]:
        for path, data in self.tables().items():
            for rel in data.get("relationships") or []:
                if rel.get("id") == ident:
                    return path, data, rel
        raise EditError(f"no relationship {ident} in {self.folder}")

    def used_ids(self) -> set[str]:
        used = set()
        for data in self.tables().values():
            used.add(data["id"])
            used.update(a.get("id") for a in data["attributes"])
            used.update(r.get("id") for r in data.get("relationships") or [])
        return used

    def unique_id(self, base: str) -> str:
        used = self.used_ids()
        ident, n = base, 1
        while ident in used:
            n += 1
            ident = f"{base}_{n}"
        return ident

    def like(self) -> str | None:
        return next(iter(self.before.values()), None)


_ERRORS: dict[str, frozenset[str]] = {}  # folder content hash -> its model_errors, most recent last
_ERRORS_KEPT = 4
_ERRORS_LOCK = threading.Lock()


def _errors(folder_files: dict[str, str], platforms) -> frozenset[str]:
    """model_errors of a folder, remembered by content so that an edit's result is not checked twice."""
    digest = hashlib.sha1()
    for path, text in sorted(folder_files.items()):
        digest.update(f"{len(path)}:{path}{len(text)}:{text}".encode())
    key = digest.hexdigest()
    with _ERRORS_LOCK:
        found = _ERRORS.pop(key, None)
        if found is not None:
            _ERRORS[key] = found
            return found
    found = frozenset(model_errors(folder_files, platforms))  # outside the lock: it is slow
    with _ERRORS_LOCK:
        _ERRORS[key] = found
        while len(_ERRORS) > _ERRORS_KEPT:
            del _ERRORS[next(iter(_ERRORS))]
    return found


def _locate(files: dict[str, str], ident: str, kind: str) -> str:
    """The model folder that declares the table, column or relationship `ident`."""
    if not isinstance(ident, str):
        raise EditError(f"{kind} id must be text")
    for path, text in sorted(table_files(files).items()):
        folder = model_dir(path)
        data = _load(text) if folder and ident in text else None
        if not isinstance(data, dict):
            continue
        if kind == "table" and data.get("id") == ident:
            return folder
        if kind == "column" and any(isinstance(a, dict) and a.get("id") == ident
                                    for a in data.get("attributes") or []):
            return folder
        if kind == "relationship" and any(isinstance(r, dict) and r.get("id") == ident
                                          for r in data.get("relationships") or []):
            return folder
    raise EditError(f"no {kind} {ident}")


def _column_data(column: dict, ident: str) -> dict:
    if not isinstance(column, dict):
        raise EditError("a column must be a mapping")
    for key in ("name", "type"):
        if key not in column:
            raise EditError(f"the column is missing {key}")
    out = {"id": ident}
    if column.get("logical_name"):
        out["logical"] = {"name": column["logical_name"]}
    out["description"] = column.get("description", "")
    out["physical"] = {"name": column["name"], "type": column["type"],
                       "nullable": column.get("nullable", True)}
    out["classification"] = column.get("classification", "unclassified")
    return out


def _mapping(rel: dict) -> dict:
    if not isinstance(rel.get("columns"), dict):
        raise EditError(f"relationship {rel.get('id')} has no column mapping to work with")
    return rel["columns"]


def _keys(table: dict) -> dict:
    if "keys" not in table:
        table["keys"] = {"primary": [], "unique": []}
    return table["keys"]


def _set_primary(table: dict, name: str, primary: bool) -> None:
    names = _keys(table).setdefault("primary", [])
    if primary and name not in names:
        names.append(name)
    elif not primary and name in names:
        names.remove(name)


def _rename_in_table(table: dict, old: str, new: str) -> None:
    keys = table.get("keys") or {}
    if "primary" in keys:
        keys["primary"] = [new if n == old else n for n in keys["primary"]]
    for group in keys.get("unique") or []:
        group[:] = [new if n == old else n for n in group]
    for index in table.get("indexes") or []:
        index["columns"] = [new if n == old else n for n in index["columns"]]
    for rel in table.get("relationships") or []:
        rel["columns"] = {(new if k == old else k): v for k, v in _mapping(rel).items()}


def _table_label(table: dict) -> str:
    physical = table.get("physical") or {}
    schema, name = physical.get("schema"), physical.get("name")
    return f"{schema}.{name}" if schema and name else str(name or table.get("id"))


def _refuse_duplicate(table: dict, name, ignore: dict | None = None) -> None:
    """Column names are compared exactly: platform.yaml has no case-folding setting."""
    if any(a is not ignore and (a.get("physical") or {}).get("name") == name for a in table["attributes"]):
        raise EditError(f"table {_table_label(table)} already has a column named {name}")


def _refuse_duplicates_in(table: dict) -> None:
    seen = set()
    for a in table.get("attributes") or []:
        name = (a.get("physical") or {}).get("name") if isinstance(a, dict) else None
        if name is not None and name in seen:
            raise EditError(f"table {_table_label(table)} already has a column named {name}")
        seen.add(name)


def _add_column(m: _Folder, edit: dict) -> None:
    table_id, column = _need(edit, "table", "column")
    _, table = m.table(table_id)
    if not isinstance(column, dict) or "name" not in column:
        raise EditError("add_column: the column needs a name")
    _refuse_duplicate(table, column["name"])
    ident = m.unique_id(f"{table_id}.{_snake(column['name'])}")
    table["attributes"].append(_column_data(column, ident))
    if column.get("pk"):
        _set_primary(table, column["name"], True)


def _update_column(m: _Folder, edit: dict) -> None:
    (ident,) = _need(edit, "id")
    fields = _fields(edit, COLUMN_FIELDS)
    _, table, attribute = m.column(ident)
    physical = attribute.setdefault("physical", {})
    old_name = physical.get("name")
    for key in ("type", "nullable"):
        if key in fields:
            physical[key] = fields[key]
    if "description" in fields:
        attribute["description"] = fields["description"]
    if "classification" in fields:
        attribute["classification"] = fields["classification"]
    if "logical_name" in fields:
        _set_logical(attribute, "id", fields["logical_name"])
    if "name" in fields and fields["name"] != old_name:
        _refuse_duplicate(table, fields["name"], ignore=attribute)
        physical["name"] = fields["name"]
        _rename_in_table(table, old_name, fields["name"])
        for other in m.tables().values():
            for rel in other.get("relationships") or []:
                if rel.get("to") == table["id"]:
                    rel["columns"] = {k: (fields["name"] if v == old_name else v)
                                      for k, v in _mapping(rel).items()}
    if "pk" in fields:
        _set_primary(table, physical["name"], bool(fields["pk"]))


def _delete_column(m: _Folder, edit: dict) -> None:
    (ident,) = _need(edit, "id")
    path, table, attribute = m.column(ident)
    name = (attribute.get("physical") or {}).get("name")
    for other_path, other in m.tables().items():
        for rel in other.get("relationships") or []:
            if other is table and name in _mapping(rel):
                raise EditError(f"{name} is used by relationship {rel['id']} in {other_path}; "
                                "delete or change the relationship first")
            if rel.get("to") == table["id"] and name in _mapping(rel).values():
                raise EditError(f"{name} is used by relationship {rel['id']} in {other_path} "
                                f"({other['id']}); delete or change the relationship first")
    table["attributes"] = [a for a in table["attributes"] if a is not attribute]
    keys = table.get("keys")
    if keys:
        if "primary" in keys:
            keys["primary"] = [n for n in keys["primary"] if n != name]
        if "unique" in keys:
            keys["unique"] = [g for g in ([n for n in group if n != name] for group in keys["unique"]) if g]
    if "indexes" in table:
        for index in table["indexes"]:
            index["columns"] = [n for n in index["columns"] if n != name]
        table["indexes"] = [i for i in table["indexes"] if i["columns"]]


def _add_table(m: _Folder, edit: dict) -> None:
    schema, name, kind, description, owner, columns, primary = _need(
        edit, "schema", "name", "kind", "description", "owner", "columns", "primary")
    if not isinstance(columns, list) or not columns:
        raise EditError("add_table: at least one column is needed")
    siblings = [d for d in m.tables().values() if isinstance(d.get("physical"), dict)]
    if not siblings:
        raise EditError(f"{m.folder} has no table to take service and database from")
    if not all(isinstance(siblings[0]["physical"].get(key), str) for key in ("service", "database")):
        raise EditError(f"{siblings[0]['id']} has no service or database to copy")
    physical = {"service": siblings[0]["physical"]["service"],
                "database": siblings[0]["physical"]["database"], "schema": schema, "name": name}
    ident = m.unique_id(f"{m.platform}.{m.prefix()}.{_snake(schema)}.{_snake(name)}")
    table = {"id": ident, "kind": kind, "description": description, "physical": physical,
             "owner": owner, "attributes": []}
    seen = set()
    for column in columns:
        if not isinstance(column, dict) or "name" not in column:
            raise EditError("add_table: every column needs a name")
        if column["name"] in seen:
            raise EditError(f"add_table: column {column['name']} is listed twice")
        seen.add(column["name"])
        base = f"{ident}.{_snake(column['name'])}"
        used = {a["id"] for a in table["attributes"]}
        column_id, n = base, 1
        while column_id in used or column_id in m.used_ids():
            n += 1
            column_id = f"{base}_{n}"
        table["attributes"].append(_column_data(column, column_id))
    names = list(primary) + [c["name"] for c in columns if c.get("pk") and c["name"] not in primary]
    table.update({"keys": {"primary": names, "unique": []}, "indexes": [], "relationships": []})
    path = f"{m.folder}/{_safe_stem(file_stem(m.platform_def(), table))}.yaml"
    if path in m.before:
        raise EditError(f"{path} already exists")
    _refuse_case_clash(m, path)
    m.data[path] = table
    m.added = ident
    area = edit.get("area")
    if area:
        areas = m.manifest().setdefault("subject_areas", {})
        areas.setdefault(area, []).append(ident)


def _delete_table(m: _Folder, edit: dict) -> None:
    (ident,) = _need(edit, "id")
    path, table = m.table(ident)
    for other_path, other in m.tables().items():
        if other is table:
            continue
        if any(r.get("to") == ident for r in other.get("relationships") or []) \
                or ident in (other.get("depends_on") or []):
            raise EditError(f"{ident} is used by {other_path} ({other['id']}); "
                            "remove that relationship or dependency first")
    del m.data[path]
    for ids in (m.data.get(m.manifest_path, {}).get("subject_areas") or {}).values():
        ids[:] = [i for i in ids if i != ident]


def _set_table(m: _Folder, edit: dict) -> None:
    (ident,) = _need(edit, "id")
    fields = _fields(edit, TABLE_FIELDS)
    path, table = m.table(ident)
    if "description" in fields:
        table["description"] = fields["description"]
    if "owner" in fields:
        table["owner"] = fields["owner"]
    if "logical_name" in fields:
        _set_logical(table, "kind", fields["logical_name"])
    for key in ("schema", "name"):
        if key in fields:
            table["physical"][key] = fields[key]
    if "schema" in fields or "name" in fields:
        new = f"{m.folder}/{_safe_stem(file_stem(m.platform_def(), table))}.yaml"
        if new != path:
            if new in m.before:
                raise EditError(f"{new} already exists")
            _refuse_case_clash(m, new, own=path)
            m.data[new] = m.data.pop(path)
            m.moved[new] = m.moved.pop(path, path)


def _check_columns(m: _Folder, edit: dict, source: dict, target: dict, columns) -> None:
    if not isinstance(columns, dict) or not columns:
        raise EditError(f"{edit['op']}: columns must map at least one source column to a target column")
    have_source = {(a.get("physical") or {}).get("name") for a in source["attributes"]}
    have_target = {(a.get("physical") or {}).get("name") for a in target["attributes"]}
    for left, right in columns.items():
        if left not in have_source:
            raise EditError(f"{source['id']} has no column {left}")
        if right not in have_target:
            raise EditError(f"{target['id']} has no column {right}")


def _target(m: _Folder, files: dict[str, str], ident: str) -> dict:
    try:
        return m.table(ident)[1]
    except EditError:
        pass
    try:
        _locate(files, ident, "table")
    except EditError:
        raise EditError(f"no table or view {ident}") from None
    raise EditError(f"{ident} is in another model; a relationship can only join tables of one model")


def _add_relationship(m: _Folder, files: dict[str, str], edit: dict) -> None:
    table_id, to, columns, cardinality = _need(edit, "table", "to", "columns", "cardinality")
    _, source = m.table(table_id)
    target = _target(m, files, to)
    _check_columns(m, edit, source, target, columns)
    ident = m.unique_id(f"{m.platform}.{m.prefix()}.rel."
                        f"{table_id.rsplit('.', 1)[1]}__{to.rsplit('.', 1)[1]}")
    source.setdefault("relationships", []).append({
        "id": ident, "to": to, "columns": dict(columns), "cardinality": cardinality,
        "identifying": bool(edit.get("identifying", False))})


def _update_relationship(m: _Folder, files: dict[str, str], edit: dict) -> None:
    (ident,) = _need(edit, "id")
    fields = _fields(edit, RELATIONSHIP_FIELDS)
    _, source, rel = m.relationship(ident)
    if "to" in fields:
        rel["to"] = fields["to"]
    target = _target(m, files, rel["to"])
    if "columns" in fields:
        rel["columns"] = dict(fields["columns"]) if isinstance(fields["columns"], dict) else fields["columns"]
    if "to" in fields or "columns" in fields:
        _check_columns(m, edit, source, target, rel["columns"])
    for key in ("cardinality", "identifying"):
        if key in fields:
            rel[key] = fields[key]


def _delete_relationship(m: _Folder, edit: dict) -> None:
    (ident,) = _need(edit, "id")
    _, table, rel = m.relationship(ident)
    table["relationships"] = [r for r in table["relationships"] if r is not rel]


def _set_table_yaml(m: _Folder, edit: dict) -> None:
    ident, text = _need(edit, "id", "text")
    path, _ = m.table(ident)
    if not isinstance(text, str):
        raise EditError("set_table_yaml: text must be a string")
    try:
        data = yamlio.load(text)
    except yaml.YAMLError as error:
        raise EditError(f"the YAML does not parse: {str(error)[:300]}") from None
    if not isinstance(data, dict):
        raise EditError("the YAML must be a mapping")
    if data.get("id") != ident:
        raise EditError(f"the id must stay {ident}")
    if isinstance(data.get("physical"), dict):
        _refuse_duplicates_in(data)
    m.data[path] = data
    like = m.before[path]
    text = text.replace("\r\n", "\n")
    m.overrides[path] = text.replace("\n", "\r\n") if "\r\n" in like else text


def _changes(m: _Folder) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    like = m.like()
    for path, data in m.data.items():
        if path in m.old and m.old[path] == data:
            continue
        own = m.before.get(m.moved.get(path, path), like)
        out[path] = m.overrides.get(path) or dump(data, own)
    for path, old in m.old.items():
        if isinstance(old, dict) and path not in m.data:
            out[path] = None
    return out


def _orphan_area(error: str, ident: str) -> bool:
    return f" lists {ident}, which is not a table or view of this model" in error


def apply_edit(files: dict[str, str], edit: dict) -> dict[str, str | None]:
    """The paths the edit changes: text for a written file, None for a deleted one."""
    if not isinstance(edit, dict) or "op" not in edit:
        raise EditError("the edit needs an op")
    op = edit["op"]
    by_id = {"delete_table": "table", "set_table": "table", "set_table_yaml": "table",
             "update_column": "column", "delete_column": "column",
             "update_relationship": "relationship", "delete_relationship": "relationship"}
    by_key = {"add_column": "table", "add_relationship": "table"}
    if op == "add_table":
        (folder,) = _need(edit, "model")
        if not isinstance(folder, str) or model_dir(f"{folder.rstrip('/')}/{MANIFEST}") != folder.rstrip("/"):
            raise EditError("add_table: model must be a folder like models/<platform>/<model>")
        folder = folder.rstrip("/")
        if not any(model_dir(p) == folder for p in files):
            raise EditError(f"no model {folder}")
    elif op in by_id:
        (ident,) = _need(edit, "id")
        folder = _locate(files, ident, by_id[op])
    elif op in by_key:
        (ident,) = _need(edit, by_key[op])
        folder = _locate(files, ident, "table")
    else:
        raise EditError(f"unknown op {op!r}")

    m = _Folder(files, folder)
    m.added = None
    if op == "add_table":
        _add_table(m, edit)
    elif op == "add_column":
        _add_column(m, edit)
    elif op == "update_column":
        _update_column(m, edit)
    elif op == "delete_column":
        _delete_column(m, edit)
    elif op == "delete_table":
        _delete_table(m, edit)
    elif op == "set_table":
        _set_table(m, edit)
    elif op == "add_relationship":
        _add_relationship(m, files, edit)
    elif op == "update_relationship":
        _update_relationship(m, files, edit)
    elif op == "delete_relationship":
        _delete_relationship(m, edit)
    else:
        _set_table_yaml(m, edit)

    result = _changes(m)
    if not result:
        return {}
    after = {p: t for p, t in m.before.items() if p not in result}
    after.update({p: t for p, t in result.items() if t is not None})
    m.platform_def()
    platforms = m.platforms
    known = _errors(m.before, platforms)
    for new_path, old_path in m.moved.items():
        known = {e.replace(old_path, new_path) for e in known}
    new = sorted(e for e in _errors(after, platforms) if e not in known)
    if m.added and any(not _orphan_area(e, m.added) for e in new):
        # a table whose file is invalid is not a table of the model, so its subject-area entry
        # is flagged too; that is a consequence, not a second problem
        new = [e for e in new if not _orphan_area(e, m.added)]
    if new:
        more = f" (and {len(new) - 5} more)" if len(new) > 5 else ""
        raise EditError("the edit would break the model: " + "; ".join(new[:5]) + more)
    return result
