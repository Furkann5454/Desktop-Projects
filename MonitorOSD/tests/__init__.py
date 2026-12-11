import os
import sys
import tempfile

# The app's modules import each other by name; settings go to a throwaway folder so the user's
# config.json is neither read nor written.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["XDG_CONFIG_HOME"] = tempfile.mkdtemp(prefix="monitorosd-test-")
