# version.py
import os, sys
import django

print(f"Django {django.get_version()}, instalado en {os.path.relpath(sys.prefix)}")