"""Transform Galaxy data into module/role contracts and documentation grades."""

from __future__ import annotations

from typing import Any

from .client import load_yaml

# --------------------------------------------------------------------------- helpers


def _text(value: Any) -> str:
    """Flatten Ansible's str-or-list-of-str description fields."""
    if value is None:
        return ""
    if isinstance(value, list):
        return " ".join(str(v) for v in value if v is not None).strip()
    return str(value).strip()


def _options_to_dict(options: Any) -> dict[str, Any]:
    """galaxy-importer stores options/return values as lists with a 'name' key; normalize to dicts."""
    if isinstance(options, dict):
        return options
    out: dict[str, Any] = {}
    for opt in options or []:
        if isinstance(opt, dict) and opt.get("name"):
            opt = dict(opt)
            name = opt.pop("name")
            for nested in ("suboptions", "contains"):
                if nested in opt:
                    opt[nested] = _options_to_dict(opt[nested])
            out[name] = opt
    return out


def _clean_param(spec: dict[str, Any]) -> dict[str, Any]:
    keep = (
        "description", "type", "required", "default", "choices", "aliases",
        "elements", "no_log", "version_added", "deprecated",
    )
    out = {k: spec[k] for k in keep if k in spec}
    if "description" in out:
        out["description"] = _text(out["description"])
    if spec.get("suboptions"):
        out["suboptions"] = {k: _clean_param(v) for k, v in _options_to_dict(spec["suboptions"]).items()}
    return out


def _clean_return(spec: dict[str, Any]) -> dict[str, Any]:
    keep = ("description", "returned", "type", "elements", "sample", "version_added")
    out = {k: spec[k] for k in keep if k in spec}
    if "description" in out:
        out["description"] = _text(out["description"])
    if spec.get("contains"):
        out["contains"] = {k: _clean_return(v) for k, v in _options_to_dict(spec["contains"]).items()}
    return out


def contents_of_type(version_meta: dict[str, Any], content_type: str) -> list[dict[str, Any]]:
    contents = (version_meta.get("metadata") or {}).get("contents") or []
    return sorted(
        ({"name": c.get("name"), "description": c.get("description")}
         for c in contents if c.get("content_type") == content_type),
        key=lambda c: c["name"] or "",
    )


def find_content(docs_blob: dict[str, Any], content_type: str, name: str) -> dict[str, Any] | None:
    for item in docs_blob.get("contents") or []:
        if item.get("content_type") == content_type and item.get("content_name") == name:
            return item
    return None


# --------------------------------------------------------------------------- modules


def module_spec(fqcn: str, version: str, item: dict[str, Any]) -> dict[str, Any]:
    ds = item.get("doc_strings") or {}
    doc = ds.get("doc") or {}
    options = _options_to_dict(doc.get("options"))
    returns = _options_to_dict(ds.get("return"))
    attributes = doc.get("attributes") or {}
    return {
        "module": f"{fqcn}.{item.get('content_name')}",
        "collection_version": version,
        "short_description": doc.get("short_description"),
        "description": _text(doc.get("description")),
        "version_added": doc.get("version_added"),
        "author": doc.get("author"),
        "requirements": doc.get("requirements"),
        "notes": doc.get("notes"),
        "deprecated": doc.get("deprecated"),
        "attributes": {
            k: {"support": v.get("support"), "description": _text(v.get("description"))}
            for k, v in (attributes.items() if isinstance(attributes, dict) else [])
            if isinstance(v, dict)
        },
        "inputs": {k: _clean_param(v) for k, v in options.items()},
        "required_inputs": sorted(k for k, v in options.items() if v.get("required")),
        "outputs": {k: _clean_return(v) for k, v in returns.items()},
        "examples": ds.get("examples"),
    }


# --------------------------------------------------------------------------- roles


def _role_file(files: dict[str, bytes], role: str, *names: str) -> bytes | None:
    for n in names:
        raw = files.get(f"roles/{role}/{n}")
        if raw is not None:
            return raw
    return None


def _facts_set(files: dict[str, bytes], role: str) -> list[str]:
    """Collect variable names a role publishes via set_fact (its de-facto outputs)."""
    facts: set[str] = set()
    prefix = f"roles/{role}/tasks/"
    for path, raw in files.items():
        if not path.startswith(prefix):
            continue
        tasks = load_yaml(raw)
        stack = list(tasks) if isinstance(tasks, list) else []
        while stack:
            task = stack.pop()
            if not isinstance(task, dict):
                continue
            for key in ("block", "rescue", "always"):
                if isinstance(task.get(key), list):
                    stack.extend(task[key])
            for key in ("set_fact", "ansible.builtin.set_fact"):
                body = task.get(key)
                if isinstance(body, dict):
                    facts.update(k for k in body if k not in ("cacheable",))
    return sorted(facts)


def role_names(files: dict[str, bytes]) -> list[str]:
    return sorted({p.split("/")[1] for p in files if p.startswith("roles/") and p.count("/") >= 2})


def role_spec(fqcn: str, version: str, role: str, files: dict[str, bytes], blob_item: dict[str, Any] | None) -> dict[str, Any]:
    meta = load_yaml(_role_file(files, role, "meta/main.yml", "meta/main.yaml")) or {}
    arg_file = load_yaml(_role_file(files, role, "meta/argument_specs.yml", "meta/argument_specs.yaml")) or {}
    arg_specs = (arg_file.get("argument_specs") if isinstance(arg_file, dict) else None) or (
        meta.get("argument_specs") if isinstance(meta, dict) else None
    ) or {}
    defaults = load_yaml(_role_file(files, role, "defaults/main.yml", "defaults/main.yaml"))
    defaults = defaults if isinstance(defaults, dict) else {}
    readme = _role_file(files, role, "README.md", "README.rst")
    galaxy_info = (meta.get("galaxy_info") if isinstance(meta, dict) else None) or {}

    entry_points = {}
    for ep, spec in (arg_specs.items() if isinstance(arg_specs, dict) else []):
        spec = spec or {}
        opts = _options_to_dict(spec.get("options"))
        entry_points[ep] = {
            "short_description": spec.get("short_description"),
            "description": _text(spec.get("description")),
            "inputs": {k: _clean_param(v) for k, v in opts.items()},
            "required_inputs": sorted(k for k, v in opts.items() if v.get("required")),
        }

    return {
        "role": f"{fqcn}.{role}",
        "collection_version": version,
        "description": galaxy_info.get("description"),
        "author": galaxy_info.get("author"),
        "min_ansible_version": galaxy_info.get("min_ansible_version"),
        "platforms": galaxy_info.get("platforms"),
        "dependencies": meta.get("dependencies") if isinstance(meta, dict) else None,
        "has_argument_specs": bool(entry_points),
        "entry_points": entry_points,
        "defaults": defaults,
        "undocumented_defaults": sorted(
            k for k in defaults
            if not any(k in ep["inputs"] for ep in entry_points.values())
        ) if entry_points else None,
        "outputs": {
            "facts_set": _facts_set(files, role),
            "note": "Roles have no formal output contract; these are variables published via set_fact in tasks/.",
        },
        "readme": (readme.decode("utf-8", errors="replace")[:8000] if readme else None),
        "galaxy_readme_present": bool(blob_item and blob_item.get("readme_html")),
    }


# --------------------------------------------------------------------------- grading

GRADE_BANDS = [(90, "A"), (80, "B"), (70, "C"), (60, "D"), (0, "F")]


def letter(score: float) -> str:
    return next(g for floor, g in GRADE_BANDS if score >= floor)


def _ratio(n: int, d: int) -> float:
    return 1.0 if d == 0 else n / d


def _score_module(item: dict[str, Any]) -> tuple[float, list[str]]:
    ds = item.get("doc_strings") or {}
    doc = ds.get("doc") or {}
    issues: list[str] = []
    if not doc:
        return 0.0, ["no DOCUMENTATION block"]
    options = _options_to_dict(doc.get("options"))
    returns = _options_to_dict(ds.get("return"))

    checks: list[tuple[float, bool, str]] = [
        (10, bool(doc.get("short_description")), "missing short_description"),
        (15, bool(_text(doc.get("description"))), "missing description"),
        (5, bool(doc.get("author")), "missing author"),
        (20, bool((ds.get("examples") or "").strip()), "missing EXAMPLES"),
        (15, bool(returns), "missing RETURN block"),
        (5, bool(doc.get("attributes")), "missing attributes (check_mode/diff support)"),
    ]
    score = sum(w for w, ok, _ in checks if ok)
    issues += [msg for _, ok, msg in checks if not ok]

    # Option completeness (25 pts): description + type for every parameter.
    if options:
        described = [k for k, v in options.items() if _text(v.get("description"))]
        typed = [k for k, v in options.items() if v.get("type")]
        score += 15 * _ratio(len(described), len(options)) + 10 * _ratio(len(typed), len(options))
        missing = sorted(set(options) - set(described))
        if missing:
            issues.append(f"options without description: {', '.join(missing[:10])}")
        untyped = sorted(set(options) - set(typed))
        if untyped:
            issues.append(f"options without type: {', '.join(untyped[:10])}")
    else:
        score += 25

    # Return-value descriptions (5 pts).
    if returns:
        rd = [k for k, v in returns.items() if _text(v.get("description"))]
        score += 5 * _ratio(len(rd), len(returns))
    return score, issues


def _score_role(role: str, files: dict[str, bytes] | None, blob_item: dict[str, Any] | None) -> tuple[float, list[str]]:
    issues: list[str] = []
    score = 0.0
    has_readme = bool(blob_item and blob_item.get("readme_html")) or bool(
        files and _role_file(files, role, "README.md", "README.rst")
    )
    if has_readme:
        score += 30
    else:
        issues.append("missing README")
    if files is None:
        issues.append("artifact not inspected; argument_specs unknown")
        return score, issues
    spec = role_spec("", "", role, files, blob_item)
    if spec["description"]:
        score += 10
    else:
        issues.append("missing galaxy_info.description in meta/main.yml")
    if spec["has_argument_specs"]:
        score += 30
        inputs = {k: v for ep in spec["entry_points"].values() for k, v in ep["inputs"].items()}
        if inputs:
            described = [k for k, v in inputs.items() if v.get("description")]
            typed = [k for k, v in inputs.items() if v.get("type")]
            score += 10 * _ratio(len(described), len(inputs)) + 5 * _ratio(len(typed), len(inputs))
            if len(described) < len(inputs):
                issues.append(f"{len(inputs) - len(described)} argument_specs options without description")
        else:
            score += 15
        undoc = spec["undocumented_defaults"] or []
        score += 15 * _ratio(len(spec["defaults"]) - len(undoc), len(spec["defaults"]))
        if undoc:
            issues.append(f"defaults not in argument_specs: {', '.join(undoc[:10])}")
    else:
        issues.append("no meta/argument_specs.yml (inputs are not validated or documented)")
    return score, issues


def role_quality(role: str, files: dict[str, bytes]) -> dict[str, Any]:
    """Documentation score of one role, on the same rubric as a collection's roles."""
    score, issues = _score_role(role, files, None)
    return {"score": round(score, 1), "grade": letter(score), "issues": issues}


def grade(
    fqcn: str,
    version: str,
    version_meta: dict[str, Any],
    docs_blob: dict[str, Any],
    files: dict[str, bytes] | None,
) -> dict[str, Any]:
    md = version_meta.get("metadata") or {}
    coll_checks: list[tuple[float, bool, str]] = [
        (30, bool((docs_blob.get("collection_readme") or {}).get("html")), "collection README missing"),
        (15, bool(md.get("description")), "galaxy.yml description missing"),
        (15, bool(md.get("repository")), "galaxy.yml repository URL missing"),
        (10, bool(md.get("documentation")), "galaxy.yml documentation URL missing"),
        (10, bool(md.get("issues")), "galaxy.yml issues URL missing"),
        (10, bool(md.get("license") or md.get("license_file")), "license missing"),
        (5, bool(md.get("tags")), "no tags"),
        (5, bool(files and any(p.startswith("CHANGELOG") for p in files)) if files is not None else True,
         "no CHANGELOG at collection root"),
    ]
    coll_score = sum(w for w, ok, _ in coll_checks if ok)
    coll_issues = [msg for _, ok, msg in coll_checks if not ok]

    modules = [c for c in docs_blob.get("contents") or [] if c.get("content_type") == "module"]
    mod_results = {}
    for m in modules:
        s, iss = _score_module(m)
        mod_results[m["content_name"]] = {"score": round(s, 1), "grade": letter(s), "issues": iss}

    role_list = [c["name"] for c in contents_of_type(version_meta, "role")]
    blob_roles = {c["content_name"]: c for c in docs_blob.get("contents") or [] if c.get("content_type") == "role"}
    role_results = {}
    for r in role_list:
        s, iss = _score_role(r, files, blob_roles.get(r))
        role_results[r] = {"score": round(s, 1), "grade": letter(s), "issues": iss}

    # Weighting: collection metadata 20%, content 80% split across modules/roles by count.
    content_scores = [v["score"] for v in mod_results.values()] + [v["score"] for v in role_results.values()]
    content_avg = sum(content_scores) / len(content_scores) if content_scores else None
    overall = coll_score if content_avg is None else 0.2 * coll_score + 0.8 * content_avg

    def worst(results: dict[str, Any], n: int = 10) -> list[dict[str, Any]]:
        return [
            {"name": k, **v} for k, v in sorted(results.items(), key=lambda kv: kv[1]["score"])[:n]
            if v["score"] < 90
        ]

    return {
        "collection": fqcn,
        "version": version,
        "grade": letter(overall),
        "score": round(overall, 1),
        "rubric": {
            "bands": "A>=90, B>=80, C>=70, D>=60, F<60",
            "weights": "collection metadata 20%, average module/role documentation 80%",
            "module_checks": "short_description, description, author, EXAMPLES, RETURN, attributes, "
                             "option description+type coverage, return description coverage",
            "role_checks": "README, meta description, argument_specs, option description+type coverage, "
                           "defaults covered by argument_specs",
        },
        "collection_metadata": {"score": coll_score, "grade": letter(coll_score), "issues": coll_issues},
        "modules": {
            "count": len(mod_results),
            "average": round(sum(v["score"] for v in mod_results.values()) / len(mod_results), 1) if mod_results else None,
            "grade_distribution": _dist(mod_results),
            "needs_work": worst(mod_results),
        },
        "roles": {
            "count": len(role_results),
            "average": round(sum(v["score"] for v in role_results.values()) / len(role_results), 1) if role_results else None,
            "grade_distribution": _dist(role_results),
            "needs_work": worst(role_results),
        },
    }


def _dist(results: dict[str, Any]) -> dict[str, int]:
    d = {g: 0 for _, g in GRADE_BANDS}
    for v in results.values():
        d[v["grade"]] += 1
    return d
