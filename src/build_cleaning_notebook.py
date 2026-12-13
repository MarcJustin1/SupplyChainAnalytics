"""Validate the maintained cleaning notebook without overwriting or executing it."""
from pathlib import Path
import nbformat
root = Path(__file__).resolve().parents[1]
path = root / 'notebooks/02_data_cleaning.ipynb'
nbformat.validate(nbformat.read(path, as_version=4))
print('Cleaning notebook valid. Open it in Jupyter to run the PostgreSQL workflow.')
