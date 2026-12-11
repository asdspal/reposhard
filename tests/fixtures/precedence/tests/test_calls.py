from pkg.core import run


run()


def helper():
    run()


@pytest.fixture
def fx():
    run()


def pytest_configure(config):
    run()


class TestThing:
    def test_method(self):
        run()


def test_direct():
    run()
