"""
`ecommerce_api.settings` picks the settings from the DEBUG environment variable:

* DEBUG=True  -> `ecommerce_api.settings.local`
* otherwise   -> `ecommerce_api.settings.prod`

A submodule can also be selected directly, for example
DJANGO_SETTINGS_MODULE=ecommerce_api.settings.test.
"""

import os

# Python imports this package before any of its submodules. Load nothing here when a submodule was
# selected, so that it does not depend on the variables of another environment.
if os.environ.get('DJANGO_SETTINGS_MODULE', __name__) == __name__:
    from .base import DEBUG

    if DEBUG:
        from .local import *
    else:
        from .prod import *
