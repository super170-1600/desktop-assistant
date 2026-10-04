import unittest
from unittest.mock import patch

from desktop_assistant.app import INSTANCE_NAMESPACE_ENV, SERVER_NAME, instance_name


class AppInstanceTests(unittest.TestCase):
    def test_default_instance_name_is_backward_compatible(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(SERVER_NAME, instance_name(SERVER_NAME))

    def test_explicit_namespace_is_sanitized(self):
        with patch.dict("os.environ", {INSTANCE_NAMESPACE_ENV: "build smoke / 42"}, clear=True):
            self.assertEqual(
                "DesktopAssistantSingleInstanceServer-build-smoke-42",
                instance_name(SERVER_NAME),
            )


if __name__ == "__main__":
    unittest.main()
