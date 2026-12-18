"""Offline unit tests for galaxy_mcp (no network)."""

import pytest

from galaxy_mcp import analysis
from galaxy_mcp.client import GalaxyError, parse_fqcn
from galaxy_mcp.server import _split_content_ref

GOOD_MODULE = {
    "content_type": "module",
    "content_name": "thing",
    "doc_strings": {
        "doc": {
            "short_description": "Manage things",
            "description": ["Creates and removes things."],
            "author": ["Someone"],
            "attributes": {"check_mode": {"support": "full", "description": "Can run in check mode."}},
            "options": [
                {"name": "name", "type": "str", "required": True, "description": ["Thing name."]},
                {
                    "name": "config",
                    "type": "dict",
                    "description": "Config.",
                    "suboptions": [{"name": "size", "type": "int", "default": 1, "description": "Size."}],
                },
            ],
        },
        "examples": "- example.coll.thing:\n    name: x\n",
        "return": [
            {"name": "thing", "type": "dict", "returned": "success", "description": "The thing.",
             "contains": [{"name": "id", "type": "str", "description": "ID."}]}
        ],
    },
}

BARE_MODULE = {
    "content_type": "module",
    "content_name": "bare",
    "doc_strings": {"doc": {"options": [{"name": "x"}]}, "examples": "", "return": []},
}

ROLE_FILES = {
    "roles/web/meta/main.yml": b"galaxy_info:\n  description: Web server\n  author: me\ndependencies: []\n",
    "roles/web/meta/argument_specs.yml": (
        b"argument_specs:\n  main:\n    short_description: Web\n    options:\n"
        b"      web_port:\n        type: int\n        default: 80\n        description: Port.\n"
    ),
    "roles/web/defaults/main.yml": b"web_port: 80\nweb_extra: true\n",
    "roles/web/tasks/main.yml": b"- name: Publish\n  ansible.builtin.set_fact:\n    web_url: http://x\n",
    "roles/web/README.md": b"# web\n",
    "roles/bare/tasks/main.yml": b"- ansible.builtin.debug: msg=hi\n",
}


def test_parse_fqcn():
    assert parse_fqcn("community.docker") == ("community", "docker")
    for bad in ("community", "a.b.c", "../x.y", "a b.c"):
        with pytest.raises(GalaxyError):
            parse_fqcn(bad)


def test_split_content_ref():
    assert _split_content_ref("a.b.c", None) == ("a.b", "c")
    assert _split_content_ref("c", "a.b") == ("a.b", "c")
    with pytest.raises(GalaxyError):
        _split_content_ref("c", None)


def test_module_spec_normalizes_lists():
    spec = analysis.module_spec("example.coll", "1.0.0", GOOD_MODULE)
    assert spec["module"] == "example.coll.thing"
    assert spec["required_inputs"] == ["name"]
    assert spec["inputs"]["config"]["suboptions"]["size"]["default"] == 1
    assert spec["outputs"]["thing"]["contains"]["id"]["type"] == "str"
    assert spec["attributes"]["check_mode"]["support"] == "full"


def test_role_spec():
    spec = analysis.role_spec("example.coll", "1.0.0", "web", ROLE_FILES, None)
    assert spec["has_argument_specs"]
    assert spec["entry_points"]["main"]["inputs"]["web_port"]["type"] == "int"
    assert spec["undocumented_defaults"] == ["web_extra"]
    assert spec["outputs"]["facts_set"] == ["web_url"]
    assert analysis.role_names(ROLE_FILES) == ["bare", "web"]


@pytest.mark.parametrize("score,grade", [(95, "A"), (90, "A"), (85, "B"), (72, "C"), (60, "D"), (10, "F")])
def test_letter(score, grade):
    assert analysis.letter(score) == grade


def test_grade_distinguishes_good_and_bad():
    meta = {
        "metadata": {
            "description": "d", "repository": "r", "documentation": "d", "issues": "i",
            "license": ["MIT"], "tags": ["t"],
            "contents": [{"name": "web", "content_type": "role"}, {"name": "bare", "content_type": "role"}],
        }
    }
    blob = {"collection_readme": {"html": "<p>x</p>"}, "contents": [GOOD_MODULE, BARE_MODULE]}
    files = dict(ROLE_FILES, **{"CHANGELOG.rst": b"x"})
    result = analysis.grade("example.coll", "1.0.0", meta, blob, files)

    assert result["collection_metadata"]["score"] == 100
    names = {m["name"]: m for m in result["modules"]["needs_work"]}
    assert "thing" not in names  # perfect module is not listed
    assert names["bare"]["grade"] == "F"
    roles = {r["name"]: r for r in result["roles"]["needs_work"]}
    assert roles["bare"]["grade"] == "F"
    assert result["grade"] in "ABCDF"
