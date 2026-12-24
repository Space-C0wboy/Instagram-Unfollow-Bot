"""A stand-in for the Playwright page: serves made-up HTML and buttons, never a network."""


class FakeLocator:
    def __init__(self, page, buttons=()):
        self.page = page
        self.buttons = list(buttons)

    @property
    def first(self):
        return FakeLocator(self.page, self.buttons[:1])

    @property
    def last(self):
        return self

    def nth(self, i):
        return FakeLocator(self.page, [self.buttons[i]])

    def get_by_role(self, role, name=None, exact=False):
        return self

    async def count(self):
        return len(self.buttons)

    async def inner_text(self):
        return self.buttons[0]

    async def wait_for(self, timeout=None):
        pass

    async def hover(self, timeout=None):
        pass

    async def click(self, timeout=None):
        if self.buttons:
            self.page.click(self.buttons[0])

    async def evaluate(self, script):
        # Only the Following dialog is read this way: its links, then "could it scroll?".
        return self.page.links if "getAttribute" in script else False


class FakeMouse:
    async def move(self, *args, **kwargs):
        pass

    async def wheel(self, *args):
        pass


class FakeKeyboard:
    async def press(self, key):
        pass


class FakePage:
    """`pages` maps a URL path to HTML. `after` maps a button's text to what clicking it changes:
    `html`, `url`, `header` (buttons in the profile header) or `dialog` (buttons in the dialog)."""

    def __init__(self, pages, header=(), after=None):
        self.pages = pages
        self.header = list(header)
        self.dialog = []
        self.links = []
        self.after = after or {}
        self.html = ""
        self.url = ""
        self.visited = []
        self.mouse = FakeMouse()
        self.keyboard = FakeKeyboard()

    async def goto(self, url, **kwargs):
        self.url = url
        path = url.removeprefix("https://www.instagram.com")
        self.visited.append(path)
        self.html = self.pages[path]

    async def content(self):
        return self.html

    async def wait_for_timeout(self, ms):
        pass

    def get_by_role(self, role, name=None, exact=False):
        return FakeLocator(self)  # no login prompt, no optional dialogs

    def locator(self, selector):
        return FakeLocator(self, self.header if selector == "header" else self.dialog)

    def click(self, text):
        for attr, value in self.after.get(text, {}).items():
            setattr(self, attr, value)
