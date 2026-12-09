"""CRIS v3 machine-learning components (identical to the training code in cris_v3/).

The saved models in app/models/ were pickled when these modules were imported as top-level
modules (urlnorm, urlmodel, textnorm, reputation), so app/model.py registers these aliases
before loading them.
"""
