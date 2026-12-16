"""Suite-wide setup.

The reader speaks Portuguese first; the long-standing reader tests
assert the English chrome, so the suite pins English through the
operator environment variable. Portuguese-first behaviour has its
own tests (test_reader_portuguese.py), which construct settings
explicitly and clear the pin.
"""

import os

os.environ.setdefault("CYPHERLIBRARY_READER_LANGUAGE", "en")
