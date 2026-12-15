"""A matplotlib backend for the browser: `plt.show()` sends the figures to the page.

Selected by `webrun` through the ``MPLBACKEND`` environment variable. The figures are drawn by
Agg, matplotlib's raster renderer, and sent as PNG images.
"""

import webrun
from matplotlib.backend_bases import _Backend
from matplotlib.backends.backend_agg import _BackendAgg


@_Backend.export
class _BackendWebrun(_BackendAgg):
    @staticmethod
    def show(*args, **kwargs):
        webrun.flush_figures()
