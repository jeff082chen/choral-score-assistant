"""Under the tests the engines' readings are held so that any change to them fails (pipeline/frozen.py)."""
import os

os.environ['CSA_GUARD_READINGS'] = '1'
