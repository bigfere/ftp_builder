# Third-party notices

BUILDUP bundles the following third-party assets for offline-safe local use:

| Component | Version | License | Location |
| --- | --- | --- | --- |
| Chart.js | 4.4.7 | MIT | `static/vendor/chart.umd.min.js` |
| Barlow Condensed (Latin subset) | Google Fonts | SIL OFL 1.1 | `static/fonts/barlow-condensed-*.woff2` |
| Manrope (Latin subset) | Google Fonts | SIL OFL 1.1 | `static/fonts/manrope-*.woff2` |
| Pyodide | 0.28.3 | MPL-2.0 | Loaded at runtime from jsDelivr CDN by direct-mode `index.html`; not bundled in the repository |

License texts are stored next to the assets in `static/vendor/` and
`static/fonts/`. Pyodide is used only by the pure-frontend direct mode to run
the local Python coach/analytics logic in WebAssembly; its license and
third-party notices are available at <https://github.com/pyodide/pyodide>.
