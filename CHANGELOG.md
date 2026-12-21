# CHANGELOG

<!-- version list -->

## v2.1.1 (2026-12-21)

### Bug Fixes

- Honor per-light brightness and color range overrides ([#105](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/105), [`e636346`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/e6363468a8ca664ce9b7facf91bbcba18f1d76aa))

### Other Changes

- Apply Home Assistant dependency constraints in the test matrix ([#106](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/106), [`1a6f2e9`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/1a6f2e91221fd48fc078ee0ec6e9e70d4a386e77))
- **config-flow**: Use the current config entry version ([#107](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/107), [`984e37b`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/984e37be1b1f249eb92b7320eb35eb1f10b69c36))


## v2.1.0 (2026-12-13)

Preview your home’s adaptive lighting for a specific date and time, or fast-forward through the day to see how it changes. Try it with the new `adaptive_lighting_redux.preview` action.

### Features

- Preview and fast-forward your home's adaptive lighting ([#88](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/88), [`adef3df`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/adef3df4881508a3e886a1355c0ed0b32f558b2f))

### Bug Fixes

- Fall back sooner when terrain data is unavailable ([#90](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/90), [`75d459a`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/75d459a6032d75094908aed8724eaebc8546fe95))

### Performance Improvements

- **pvgis**: Load terrain without delaying adaptation ([#92](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/92), [`0fe2cb3`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/0fe2cb31fb6544ad75af65620d3754d82cf4e5a4))
- **adaptation**: Avoid duplicate live curve calculations ([#97](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/97), [`012c219`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/012c219a878ba294eb2e81b9d31f1cf90cbb4db1))

### Other Changes

- Replace HACS naming with Marketplace ([#101](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/101), [`927402d`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/927402d7da3cbe775f958f0c468611836b2a2657))
- Show tested Home Assistant versions in check titles ([#100](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/100), [`faa5338`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/faa53385c4963cc0e6d65f3ce091a2adb058fc4d))
- **services**: Put each action in its own module ([#98](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/98), [`7df8076`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/7df80768fc07d7a4127d6217063f772aca810ca3))
- **solar**: Extract date-based geometry calculation ([#96](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/96), [`c9e6d5a`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/c9e6d5ab210faa6d1aacb14c65ed84cdfb4e34f9))
- Inject the adaptation clock ([#87](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/87), [`f111bdf`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/f111bdfc6913c3e774a4a991086f52dad525c2b1))
- **services**: Extract attached light target resolution ([#93](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/93), [`9476998`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/9476998b81ef1197ddbedb36811b992af20b65a1))
- **services**: Share action integration setup ([#99](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/99), [`6f73c2d`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/6f73c2d0929a5c7ce245dba48f9111b33cc4b0c2))
- Make time-sensitive tests deterministic ([#95](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/95), [`878e194`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/878e194a5e992f6dffe9b14fdd8aef0f488acfd3))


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
