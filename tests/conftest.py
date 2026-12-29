import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import random
import pytest
@pytest.fixture(autouse=True)
def same_luck_every_time(): random.seed(7)
