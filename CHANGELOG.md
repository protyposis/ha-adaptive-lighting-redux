# CHANGELOG

<!-- version list -->

## v2.0.1 (2026-12-09)

Improves compatibility with lights that report intermediate brightness or color temperature values during turn-on transitions.

### Bug Fixes

- **adaptation**: Respect disabled switches on light turn-on ([#79](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/79), [`e312ee0`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/e312ee0dc92838523ae2cb32671607319612e812))
- **adaptation**: Keep color adapting after intercepted turn-on ([#77](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/77), [`2fcc054`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/2fcc0549d5769c5a442b78dcfb2c07fa6a5549dd))

### Other Changes

- **logging**: Align single- and multi-target turn-on logs ([#81](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/81), [`dfab449`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/dfab4493c36f8ceff417b42419ad65b687ed6c59))
- Group changelog entries by user impact ([#84](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/84), [`799eb8c`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/799eb8c64c1f1e8aaf5d3497b8203b97396d1a95))
- **release**: Run semantic-release directly on the runner ([#82](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/82), [`abad3cb`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/abad3cb24981239209cbbed6bd63bf547e1eb5a2))
- Report line coverage as a separate check ([#80](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/80), [`6e88454`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/6e8845452901f691c6807701ad9c4d5c81e3eaed))
- Prepare stable releases through pull requests ([#76](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/76), [`4338bcf`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/4338bcf10767721342a1a3ab7e49c78b6536377b))
- Skip HA jobs for docs preview workflow changes ([#75](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/75), [`c31c09d`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/c31c09d7a06837d4392ec75fef1edfd94d11ceab))
- **docs**: Fix the GitHub Pages preview path ([#74](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/74), [`7ef3da3`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/7ef3da3aa1f8e222df9b2afe2cc3e250b2d902e0))
- Fix Dependabot auto-merge on pull requests ([#72](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/72), [`fa53a12`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/fa53a12b5ffb7c67368a3cd0bc260dbed5fa7d1a))
- Consolidate the guide to switching from Adaptive Lighting ([#73](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/73), [`7ea0cd7`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/7ea0cd7cf80cfc919de729d3b29a14381516af22))


## v2.0.0

First release of Adaptive Lighting Redux for Home Assistant.
