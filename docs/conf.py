# Configuration file for the Sphinx documentation builder.
#
# This file only contains a selection of the most common options. For a full
# list see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

# -- Path setup --------------------------------------------------------------

# If extensions (or modules to document with autodoc) are in another directory,
# add these directories to sys.path here. If the directory is relative to the
# documentation root, use os.path.abspath to make it absolute, like shown here.
#
import os
import sys
sys.path.insert(0, os.path.abspath('..'))


# -- Project information -----------------------------------------------------

project = 'Simstack'
copyright = '2021, Celso Ricardo C. Rego'
author = 'Celso Ricardo C. Rego'


# -- General configuration ---------------------------------------------------

# Add any Sphinx extension module names here, as strings. They can be
# extensions coming with Sphinx (named 'sphinx.ext.*') or your custom
# ones.
#extensions = [
#]

extensions = [
    'sphinx.ext.autosectionlabel',
    'sphinx_copybutton',
]
autosectionlabel_prefix_document = True

# Add any paths that contain templates here, relative to this directory.
templates_path = ['_templates']

# List of patterns, relative to source directory, that match files and
# directories to ignore when looking for source files.
# This pattern also affects html_static_path and html_extra_path.
exclude_patterns = ['_build', 'Thumbs.db', '.DS_Store']


# -- Options for HTML output -------------------------------------------------

# The theme to use for HTML and HTML Help pages.  See the documentation for
# a list of builtin themes.
#
html_theme = 'sphinx_rtd_theme'

# Shown at the top of every page: this branch is the frozen SimStack 1 documentation.
# Don't use "warning" here: Read the Docs strips a warning box that comes first on a page.
rst_prolog = """
.. admonition:: Legacy documentation: SimStack 1
   :class: attention

   This is the documentation for **SimStack 1**, the desktop client with WaNos.
   SimStack 1 is no longer developed. For the current version, SimStack II, see the
   `latest documentation <https://simstack.readthedocs.io/en/latest/>`_ and
   `www.simstack.de <https://www.simstack.de>`_.
"""

# The name of an image file (relative to this directory) to place at the top
# of the sidebar.
html_logo = 'assets/Simstack_logo.png'

# Add any paths that contain custom static files (such as style sheets) here,
# relative to this directory. They are copied after the builtin static files,
# so a file named "default.css" will overwrite the builtin "default.css".
# html_static_path = ['_static']
