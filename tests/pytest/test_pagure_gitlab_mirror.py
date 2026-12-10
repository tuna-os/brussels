"""Unit tests for sourcemirrors/pagure_gitlab.py.

The mirror rewrites libosinfo tarball URLs that releases.pagure.org no longer
serves. A wrong mapping makes a source fetch fail or fetch the wrong file, so
the mapping and the fall-through to the alias are tested here. BuildStream is
not installed in the unit-test environment, so a stub stands in for it.
"""

import importlib.util
import sys
import types
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
MODULE_PATH = PROJECT_ROOT / "sourcemirrors" / "pagure_gitlab.py"


class _StubSourceMirror:
    def __init__(self):
        self.supported_aliases = None

    def set_supported_aliases(self, aliases):
        self.supported_aliases = aliases


class _StubNode:
    def __init__(self, aliases):
        self.aliases = aliases
        self.validated = None

    def validate_keys(self, keys):
        self.validated = keys

    def get_str_list(self, key):
        assert key == "aliases"
        return self.aliases


@pytest.fixture(scope="module")
def mirror():
    stub = types.ModuleType("buildstream")
    stub.SourceMirror = _StubSourceMirror
    previous = sys.modules.get("buildstream")
    sys.modules["buildstream"] = stub
    try:
        spec = importlib.util.spec_from_file_location("pagure_gitlab", MODULE_PATH)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    finally:
        if previous is None:
            del sys.modules["buildstream"]
        else:
            sys.modules["buildstream"] = previous
    return module


class TestGitlabUrl:
    @pytest.mark.parametrize(
        "project, version",
        [
            ("libosinfo", "1.11.0"),
            ("osinfo-db-tools", "1.12.0"),
            ("osinfo-db", "20240701"),
        ],
    )
    def test_maps_each_libosinfo_project(self, mirror, project, version):
        name = f"{project}-{version}.tar.xz"
        assert mirror.gitlab_url(f"libosinfo/{name}") == (
            f"https://gitlab.com/api/v4/projects/libosinfo%2F{project}"
            f"/packages/generic/release-assets/v{version}/{name}"
        )

    def test_osinfo_db_is_not_taken_for_osinfo_db_tools(self, mirror):
        url = mirror.gitlab_url("libosinfo/osinfo-db-20240701.tar.xz")
        assert "projects/libosinfo%2Fosinfo-db/" in url

    @pytest.mark.parametrize(
        "source_url",
        [
            "other-project/foo-1.0.tar.xz",
            "libosinfo/libosinfo-1.11.0.tar.gz",
            "libosinfo/libosinfo-latest.tar.xz",
            "libosinfo/unknown-1.0.tar.xz",
            "libosinfo/libosinfo-1.0.tar.xz.sig",
            "prefix/libosinfo/libosinfo-1.0.tar.xz",
            "",
        ],
    )
    def test_other_urls_are_not_mapped(self, mirror, source_url):
        assert mirror.gitlab_url(source_url) is None


class TestPagureGitlab:
    def test_configure_reads_aliases(self, mirror):
        instance = mirror.PagureGitlab()
        node = _StubNode(["pagure_releases"])
        instance.configure(node)
        assert node.validated == ["aliases"]
        assert instance.supported_aliases == ["pagure_releases"]

    def test_translate_url_uses_gitlab_for_libosinfo(self, mirror):
        instance = mirror.PagureGitlab()
        url = instance.translate_url(
            alias="pagure_releases",
            alias_url="https://releases.pagure.org/",
            source_url="libosinfo/osinfo-db-tools-1.12.0.tar.xz",
            extra_data=None,
        )
        assert url.startswith("https://gitlab.com/api/v4/projects/")
        assert url.endswith("/v1.12.0/osinfo-db-tools-1.12.0.tar.xz")

    def test_translate_url_falls_back_to_alias(self, mirror):
        instance = mirror.PagureGitlab()
        url = instance.translate_url(
            alias="pagure_releases",
            alias_url="https://releases.pagure.org/",
            source_url="other/thing-1.0.tar.xz",
            extra_data=None,
        )
        assert url == "https://releases.pagure.org/other/thing-1.0.tar.xz"

    def test_setup_returns_the_mirror_class(self, mirror):
        assert mirror.setup() is mirror.PagureGitlab
