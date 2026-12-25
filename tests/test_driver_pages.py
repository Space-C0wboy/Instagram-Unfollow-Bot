"""The driver against a fake page: what it does with what Instagram shows. No browser, no network."""

from datetime import date
from pathlib import Path

import pytest
from playwright.async_api import Error as PWError

from igcleanup.driver.playwright_driver import PlaywrightDriver
from igcleanup.driver.types import (
    ActionFailed,
    Challenged,
    LoggedOut,
    PageLoadError,
    Posted,
    RateLimited,
)
from tests.fake_page import FakePage

FIXTURES = Path(__file__).parent / "fixtures" / "html"
PROFILE = (FIXTURES / "profile_active.html").read_text(encoding="utf-8")
PINNED = (FIXTURES / "profile_pinned_first.html").read_text(encoding="utf-8")
BLOCKED = (FIXTURES / "rate_limited.html").read_text(encoding="utf-8")
CHALLENGE_URL = "https://www.instagram.com/challenge/?next=/alice/"
LOGIN_URL = "https://www.instagram.com/accounts/login/"


def driver_on(page) -> PlaywrightDriver:
    d = PlaywrightDriver(Path("unused"))
    d._page = page
    return d


def unfollow_page(after_confirm) -> FakePage:
    return FakePage(
        {"/alice/": PROFILE},
        header=["Following"],
        after={"Following": {"dialog": ["Unfollow", "Cancel"]}, "Unfollow": after_confirm},
    )


def follow_page(after_click) -> FakePage:
    return FakePage({"/alice/": PROFILE}, header=["Follow"], after={"Follow": after_click})


async def test_unfollow_succeeds_when_the_button_changes():
    await driver_on(unfollow_page({"header": ["Follow"]})).unfollow("alice")


async def test_unfollow_without_any_visible_block_is_a_plain_failure():
    with pytest.raises(ActionFailed):
        await driver_on(unfollow_page({})).unfollow("alice")


REACTIONS = [
    ({"html": BLOCKED}, RateLimited),
    ({"url": CHALLENGE_URL}, Challenged),
    ({"url": LOGIN_URL}, LoggedOut),
]


@pytest.mark.parametrize(("reaction", "error"), REACTIONS)
async def test_unfollow_recognises_a_block_shown_after_the_click(reaction, error):
    with pytest.raises(error):
        await driver_on(unfollow_page(reaction)).unfollow("alice")


async def test_unfollow_recognises_a_block_even_if_the_button_changed_first():
    page = unfollow_page({"html": BLOCKED, "header": ["Follow"]})
    with pytest.raises(RateLimited):
        await driver_on(page).unfollow("alice")


async def test_unfollow_recognises_a_block_shown_instead_of_the_confirmation():
    page = unfollow_page({})
    page.after["Following"] = {"html": BLOCKED, "dialog": ["OK"]}
    with pytest.raises(RateLimited):
        await driver_on(page).unfollow("alice")


@pytest.mark.parametrize(("reaction", "error"), REACTIONS)
async def test_follow_recognises_a_block_shown_after_the_click(reaction, error):
    with pytest.raises(error):
        await driver_on(follow_page(reaction)).follow("alice")


OTHER_URL = "https://www.instagram.com/bob/"


@pytest.mark.parametrize("action", ["unfollow", "follow"])
async def test_nothing_is_clicked_if_the_page_moved_to_another_profile(action):
    page = unfollow_page({}) if action == "unfollow" else follow_page({})
    driver = driver_on(page)

    async def someone_opens_a_profile():
        page.url = OTHER_URL

    driver._act_human = someone_opens_a_profile
    with pytest.raises(PageLoadError):
        await getattr(driver, action)("alice")
    assert page.dialog == []


async def test_unfollow_is_not_confirmed_if_the_page_moved_to_another_profile():
    page = unfollow_page({"header": ["Follow"]})
    page.after["Following"]["url"] = OTHER_URL
    with pytest.raises(PageLoadError):
        await driver_on(page).unfollow("alice")
    assert page.header == ["Following"]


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


@pytest.mark.parametrize("action", ["own_username", "inspect", "unfollow", "follow", "list"])
async def test_a_raw_playwright_error_is_reported_as_a_page_load_error(action):
    driver = driver_on(FakePage({}))

    async def offline(*args, **kwargs):
        raise PWError("net::ERR_INTERNET_DISCONNECTED")

    driver._goto = offline  # stands for any Playwright call that nothing closer handles

    async def read_list():
        return [pair async for pair in driver.list_following()]

    calls = {
        "own_username": driver.own_username,
        "inspect": lambda: driver.inspect_profile("alice"),
        "unfollow": lambda: driver.unfollow("alice"),
        "follow": lambda: driver.follow("alice"),
        "list": read_list,
    }
    with pytest.raises(PageLoadError):
        await calls[action]()
