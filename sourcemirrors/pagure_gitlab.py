"""Source mirror for libosinfo tarballs that left releases.pagure.org.

releases.pagure.org answers 404 for the libosinfo release tarballs that
gnome-build-meta fetches (libosinfo, osinfo-db, osinfo-db-tools). libosinfo
publishes the same files as GitLab release assets, with the same sha256.

The mirror maps a URL such as

    pagure_releases:libosinfo/osinfo-db-tools-1.12.0.tar.xz

to

    https://gitlab.com/api/v4/projects/libosinfo%2Fosinfo-db-tools/packages/generic/release-assets/v1.12.0/osinfo-db-tools-1.12.0.tar.xz

A mirror does not change the URL in the element, so cache keys stay the
same. Other pagure_releases URLs go to the alias as before.
"""

import re
from typing import Any, Dict, Optional

from buildstream import SourceMirror

_LIBOSINFO = re.compile(
    r"^libosinfo/(?P<project>libosinfo|osinfo-db-tools|osinfo-db)-(?P<version>[0-9][0-9.]*)\.tar\.xz$"
)
_ASSETS = "https://gitlab.com/api/v4/projects/libosinfo%2F{project}/packages/generic/release-assets/v{version}/{file}"


def gitlab_url(source_url: str) -> Optional[str]:
    """Return the GitLab release asset URL for a libosinfo tarball, else None."""
    match = _LIBOSINFO.match(source_url)
    if not match:
        return None
    return _ASSETS.format(
        project=match.group("project"),
        version=match.group("version"),
        file=source_url.split("/", 1)[1],
    )


class PagureGitlab(SourceMirror):
    def configure(self, node):
        node.validate_keys(["aliases"])
        self.set_supported_aliases(node.get_str_list("aliases"))

    def translate_url(
        self,
        *,
        alias: str,
        alias_url: str,
        source_url: str,
        extra_data: Optional[Dict[str, Any]],
    ) -> str:
        return gitlab_url(source_url) or alias_url + source_url


def setup():
    return PagureGitlab
