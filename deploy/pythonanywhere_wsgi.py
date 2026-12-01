"""WSGI entry point for PythonAnywhere.

PythonAnywhere does not run `config/wsgi.py`; it imports its own file at
/var/www/notakshayrajput_pythonanywhere_com_wsgi.py. Paste this file's contents
there (Web tab -> "WSGI configuration file"). The virtualenv itself is set on the
Web tab, so Django and python-dotenv are importable here.

Production settings live in the untracked, chmod-600 `.env` file in the project
directory (see README "Deployment"). Values already set in the process
environment win over the file.
"""

import os
import sys
from pathlib import Path

from django.core.wsgi import get_wsgi_application
from dotenv import load_dotenv

PROJECT_DIR = Path("/home/notakshayrajput/warehouse-wms-api")

if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

load_dotenv(PROJECT_DIR / ".env", override=False)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_wsgi_application()
