import unittest

import deps


class DepsTest(unittest.TestCase):
    def test_requirement_names(self):
        text = "numpy>=2.0\n# comment\nPillow\n-r other.txt\nUnityPy>=1.25 ; python_version>='3.12'\n"
        self.assertEqual(deps.requirement_names(text), ["numpy", "Pillow", "UnityPy"])

    def test_missing_ignores_what_is_installed(self):
        self.assertEqual(deps.missing(["pip"]), [])
        self.assertEqual(deps.missing(["NotARealPackageXYZ"]), ["NotARealPackageXYZ"])


if __name__ == "__main__":
    unittest.main()
