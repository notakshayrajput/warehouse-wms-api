from unittest import mock

from django.test import SimpleTestCase

from config.settings import env_origins


class EnvOriginsTests(SimpleTestCase):
    def test_trailing_slashes_and_blanks_are_removed(self) -> None:
        with mock.patch.dict(
            "os.environ", {"X_ORIGINS": " http://127.0.0.1:5173/ , ,http://localhost:3000"}
        ):
            self.assertEqual(
                env_origins("X_ORIGINS", ""),
                ["http://127.0.0.1:5173", "http://localhost:3000"],
            )

    def test_default_is_used_when_unset(self) -> None:
        with mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(env_origins("X_ORIGINS", "http://a.test/"), ["http://a.test"])
