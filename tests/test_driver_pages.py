"""The driver against a fake page: what it does with what Instagram shows. No browser, no network."""

from datetime import date
from pathlib import Path

import pytest

from igcleanup.driver.playwright_driver import PlaywrightDriver
from igcleanup.driver.types import Posted
from tests.fake_page import FakePage

FIXTURES = Path(__file__).parent / "fixtures" / "html"
PINNED = (FIXTURES / "profile_pinned_first.html").read_text(encoding="utf-8")


def driver_on(page) -> PlaywrightDriver:
    d = PlaywrightDriver(Path("unused"))
    d._page = page
    return d


def post(day: str) -> str:
    return f'<html><body><time datetime="{day}T12:00:00.000Z"></time></body></html>'


def pinned_page(*, newest_unpinned: str) -> FakePage:
    return FakePage(
        {
            "/bob/": PINNED,
            "/bob/p/PINNED1/": post("2026-08-20"),
            "/bob/p/PINNED2/": post("2023-05-01"),
            "/bob/p/NEWEST3/": post(newest_unpinned),
        }
    )


async def test_a_pinned_post_newer_than_an_old_unpinned_one_is_the_last_post():
    result = await driver_on(pinned_page(newest_unpinned="2024-01-01")).inspect_profile(
        "bob", stale_before=date(2025, 9, 14)
    )
    assert isinstance(result, Posted)
    assert result.last_post_date == date(2026, 8, 20)


async def test_pinned_posts_are_not_opened_when_the_unpinned_one_is_recent():
    page = pinned_page(newest_unpinned="2026-09-01")
    result = await driver_on(page).inspect_profile("bob", stale_before=date(2025, 9, 14))
    assert result.last_post_date == date(2026, 9, 1)
    assert page.visited == ["/bob/", "/bob/p/NEWEST3/"]


def following_page(count: int) -> FakePage:
    page = FakePage(
        {
            "/": "",
            "/me/": '<meta property="og:description" content="1 Followers, 20 Following, 3 Posts">',
        }
    )
    page.links = [[f"/user{i}/", f"user{i}\nUser {i}"] for i in range(count)]
    return page


@pytest.mark.parametrize(("listed", "complete"), [(20, True), (19, False), (5, False)])
async def test_a_following_list_counts_as_complete_only_when_nobody_is_missing(
    monkeypatch, listed, complete
):
    d = driver_on(following_page(listed))

    async def me():
        return "me"

    monkeypatch.setattr(d, "_own_username", me)
    assert len([pair async for pair in d.list_following()]) == listed
    assert d.following_complete is complete
