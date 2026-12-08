import os
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

project = 'SimStack II'
copyright = f'{datetime.now(timezone.utc).year}, Wolfgang Wenzel'
author = 'Wolfgang Wenzel'
source_date_epoch = os.environ.get("SOURCE_DATE_EPOCH")
if source_date_epoch:
    docs_built_at = datetime.fromtimestamp(int(source_date_epoch), timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
else:
    docs_built_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

extensions = [
    'sphinx.ext.autodoc',
    'sphinx.ext.autosummary',
    'sphinx.ext.napoleon',
    'sphinx.ext.viewcode',
    'sphinx.ext.todo',
]

templates_path = ['_templates']

exclude_patterns = [
    '_build',
    'Thumbs.db',
    '.DS_Store',
    '.doctrees',
    'logs',
    'simstack_tree',
    '**/.git',
    '**/__pycache__',
    '*.pyc',
    '*.pyo',

    # Exclude any API-doc pages (rst) generated for tests
    'simstack/tests*.rst',
    'simstack/tests/**',
    'tests*.rst',
    'tests/**',
]

# -- Options for HTML output -------------------------------------------------
html_theme = 'furo'

html_theme_options = {
    "sidebar_hide_name": True,
    "dark_css_variables": {
        "color-background-primary": "#132738",
        "color-background-secondary": "#1e3a52",
        "color-foreground-primary": "#ffffff",
        "color-foreground-secondary": "#bac8d3",
        "color-brand-primary": "#22d5ff",
        "color-brand-content": "#0088ff",
    },
}

html_css_files = [
    'cobalt2-theme.css',
    'docs-build-badge.css',
]

html_js_files = [
    ('docs-build-badge.js', {'data-docs-built-at': docs_built_at}),
]

# If you don't have a _static folder, either create it or set this to []
html_static_path = ['_static']
