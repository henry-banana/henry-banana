"""Validate the local images and remote SVGs used by the profile."""

import re
import sys
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree


class ProfileImages(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = set()

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "img":
            self.urls.add(attributes["src"])
        elif tag == "source" and "srcset" in attributes:
            for candidate in attributes["srcset"].split(","):
                self.urls.add(candidate.strip().split()[0])


def check_image(url):
    location = urlsplit(url)
    if not location.scheme and not location.netloc:
        if not Path(unquote(location.path)).is_file():
            raise ValueError("Missing local image")
        return

    if location.scheme != "https":
        raise ValueError("Expected an HTTPS image URL")
    request = Request(url, headers={"User-Agent": "henry-banana-profile-ci/1.0"})
    with urlopen(request, timeout=15) as response:
        root = ElementTree.fromstring(response.read())
    if root.tag != "{http://www.w3.org/2000/svg}svg":
        raise ValueError("Expected an SVG image")

    # Some providers return a valid SVG error card with HTTP 200.
    text = " ".join(root.itertext()).lower()
    errors = (
        "something went wrong",
        "maximum retries exceeded",
        "rate limit exceeded",
        "error fetching",
    )
    if any(error in text for error in errors):
        raise ValueError("Image provider returned an error card")


def main():
    readme = Path("README.md").read_text(encoding="utf-8")
    images = ProfileImages()
    images.feed(readme)
    images.urls.update(re.findall(r"!\[[^\]]*\]\(([^\s)]+)\)", readme))
    if not images.urls:
        sys.exit("No profile images found")

    failed = False
    with ThreadPoolExecutor(max_workers=6) as pool:
        checks = {url: pool.submit(check_image, url) for url in sorted(images.urls)}
        for url, check in checks.items():
            try:
                check.result()
            except (OSError, ValueError, ElementTree.ParseError) as error:
                print(f"{url}: {error}", file=sys.stderr)
                failed = True
    if failed:
        sys.exit(1)
    print(f"Checked {len(images.urls)} unique profile images.")


if __name__ == "__main__":
    main()
