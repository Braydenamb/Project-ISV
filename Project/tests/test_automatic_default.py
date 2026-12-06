"""Dashboard opens photos with automatic instance separation enabled."""
import unittest
from web_app import parameters


class AutomaticDefaultTests(unittest.TestCase):
    def test_separation_is_default_and_diagnostic_opt_out_is_strict_boolean(self):
        self.assertIs(parameters({})['separate_touching'], True)
        self.assertIs(parameters({'separate_touching': False})['separate_touching'], False)
        for value in (0, 1, 'true', None):
            with self.assertRaises(ValueError):
                parameters({'separate_touching': value})


if __name__ == '__main__':
    unittest.main()
