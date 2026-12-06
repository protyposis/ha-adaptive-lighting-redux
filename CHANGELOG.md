# CHANGELOG

<!-- version list -->

## v2.0.0

First official release of Adaptive Lighting Redux for Home Assistant.

- Adjust brightness and color temperature around dawn and dusk, with configurable solar events and local horizon support.
- Set up controllers in the Home Assistant UI and attach lights with per-light settings.
- Temporarily pause adaptation for individual lights with manual control.

## v0.3.0 (2026-12-06)

### Bug Fixes

- **repairs**: Keep missing-light repairs in sync (#25)
  ([#25](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/25),
  [`596130a`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/596130af8692c857db466685189bb1523f309b07))

### Features

- **discovery**: Offer newly registered lights in Home Assistant (#24)
  ([#24](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/24),
  [`63d1839`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/63d18395010d57fa0218dc301d7637ac8392e17c))

### Testing

- Filter the asyncio deprecation from backoff only (#33)
  ([#33](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/33),
  [`26081ac`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/26081acba18eefea23d060ab06a6e6bfbbb3240b))


## v0.2.7 (2026-12-06)

### Bug Fixes

- **sensor**: Report managed lights becoming unavailable (#21)
  ([#21](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/21),
  [`8afaf9a`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/8afaf9a87ccf6b4185013e32f9e783a1f17b1d3e))


## v0.2.6 (2026-12-06)

### Bug Fixes

- **services**: Reject actions with no managed target (#20)
  ([#20](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/20),
  [`b357b51`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/b357b511928927897d4609b5b78a7a8cd53f841b))


## v0.2.5 (2026-12-06)

### Bug Fixes

- **config-entry**: Report failed controller platform unloads (#27)
  ([#27](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/27),
  [`12fb2ef`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/12fb2ef260f0177456f5962ed1f1fb6ca6cab73b))

- **config-flow**: Reapply yaml changes to imported controllers (#29)
  ([#29](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/29),
  [`faeee2b`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/faeee2be764a3e5df531943def2dd7657134d7b9))

- **privacy**: Only request terrain data for visible anchors (#26)
  ([#26](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/26),
  [`0c0a8ee`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/0c0a8ee4fd8a6a8e69e35e74153f75e9419fd367))

- **schedule**: Clear both morning overrides together (#28)
  ([#28](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/28),
  [`266d130`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/266d130e8e8070473a33230abfb20b65c56c465d))

- **sensor**: Expose adaptation status as an enum (#10)
  ([#10](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/10),
  [`d7e75bf`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/d7e75bf7730acb02224f5d4e73d5673223da0bd2))

- **services**: Translate the missing manual control target error (#9)
  ([#9](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/9),
  [`27614cc`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/27614cc06e7ea0487ce74c36c8914981add47a64))

### Documentation

- **readme**: Hide installation in Home Assistant Marketplace (#22)
  ([#22](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/22),
  [`bbb9c35`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/bbb9c3536307ca2a64b69bb50ee3aa16bdd23919))

### Testing

- **config-flow**: Verify recovery and cover all setup paths (#11)
  ([#11](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/11),
  [`d8b0b9c`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/d8b0b9caebbda28c395e92ec8d6486edec2b1566))


## v0.2.4 (2026-12-05)

### Bug Fixes

- **config-entry**: Unload simulated lights through their platform (#17)
  ([#17](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/17),
  [`02c95c9`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/02c95c91fbe01c701e9a92b3fd0308bb62000020))

### Testing

- **controller**: Cover scheduling and reported adaptive values (#18)
  ([#18](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/18),
  [`b66774f`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/b66774f6121f63401555b3e1ceb527189d571aa2))

- **horizon**: Cover cache reuse and recovery (#12)
  ([#12](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/12),
  [`0810c19`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/0810c196af08a1041c971d863aa85f13d4852be2))

- **interceptor**: Cover passthrough when adaptation is unavailable (#19)
  ([#19](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/19),
  [`e46330e`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/e46330eede133f6c1ba5d72a5b7340bb9d6b9fbc))

- **lights**: Cover capability and target lookup fallbacks (#13)
  ([#13](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/13),
  [`a824160`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/a8241608f0a503e51af5053c4293b1705e7c2825))

- **lights**: Cover stored overrides and command fallbacks (#16)
  ([#16](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/16),
  [`da5f044`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/da5f04480eec8277eeef8b00d4d3bbaefd004d53))

- **migrations**: Cover conservative cleanup and retries (#15)
  ([#15](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/15),
  [`dda5f37`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/dda5f3752525a15fca832907c3f48b8402bb8da1))

- **solar**: Cover timezone and anchor fallbacks (#14)
  ([#14](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/14),
  [`091325c`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/091325c02c125f43b10b86771c5fb07aa82e2ee1))


## v0.2.3 (2026-12-05)

### Bug Fixes

- **diagnostics**: Redact home coordinates from exports (#8)
  ([#8](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/8),
  [`27fda55`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/27fda55c8fd286b9978eccfdc45b2b5a227b863a))


## v0.2.2 (2026-12-05)

### Bug Fixes

- Remove the deprecated Home Assistant solar API call (#7)
  ([#7](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/7),
  [`6053caa`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/6053caac13ca0c4363268cb76fba37134bb1d71c))


## v0.2.1 (2026-12-05)

### Bug Fixes

- **ci**: Publish PR previews when CI completes (#6)
  ([#6](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/6),
  [`699a8e8`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/699a8e868ee7a508f428c2c01162ee487b2b7dbe))


## v0.2.0 (2026-12-05)

### Bug Fixes

- Reduce HA setup warning noise
  ([`dfa50cd`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/dfa50cd49eb2cba28760535d25cd83def31ee5d6))

- **adaptation**: Clamp native color temperature to device range (#5)
  ([#5](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/5),
  [`5a562f5`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/5a562f5e116ad27102e71d51b4a4505e2cc35c47))

- **brightness**: Anchor evening ramp date to daylight window after midnight
  ([`c3b7ee2`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/c3b7ee2a3aeec360b7313a1ec994ef0fc6797ba5))

- **ci**: Node 22, unified bot filter, no synthetic commit
  ([`55db3ad`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/55db3ad146d91a73fd4ed5ce70bdb33a14ca30da))

- **ci**: Revert hacs job if to env.GITEA_ACTIONS (vars context unavailable in Gitea)
  ([`51c795b`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/51c795bbf4098aa307a77c3730ef4a1681ecded8))

- **ci**: Validate PR state in sweep single-PR mode; fix sticky comment targeting
  ([`821028f`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/821028f801066eedf2a2416873767679e5fc27fe))

- **ci**: Validate private PRs and wait for CI before previews (#2)
  ([#2](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/2),
  [`4c4f9f7`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/4c4f9f74f4b2053316aa66a96ca88bef3ed3c399))

- **config**: Remove invalid brightness_mode from dev config
  ([`9001cd5`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/9001cd59f97648eea19b2efea51416d5acf43c72))

- **config-flow**: Keep controller subentry first in integration page list
  ([`390396f`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/390396fc637c8b6e49825dc24b3a3dc1fb95beed))

- **config-flow**: Make group-expansion notice conditional and remove hardcoded strings
  ([`6befb29`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/6befb29c40ae4e1a7536037ea830f78db54cf5bd))

- **controller**: Adapt lights immediately when enable switch is toggled
  ([`05a55d4`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/05a55d4af5f245c0c7b72ab9f8184f5b14b76b22))

- **controller**: Add @callback and while-loop to schedule timer callbacks
  ([`373f2fb`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/373f2fb478dc3698ab859f2f7b481ac93a45121c))

- **controller**: Cancel timers on homeassistant_stop to prevent lingering timers
  ([`e76ee91`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/e76ee91ecffd05764cab7130a45ea931abc2922b))

- **controller**: Invalidate room clamp on light reconfigure
  ([`4eebb0f`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/4eebb0f1c57e0e64a51b8d1d5e9ba0a9a5e0f605))

- **controller**: Refresh solar events at local midnight
  ([`a038cdc`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/a038cdc0c575fe0e310c2b8dfd195e6192957a04))

- **controller**: Stop faking manual refresh on state changes
  ([`00bd16d`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/00bd16d141350b098312420bacf264d7426e5da0))

- **i18n**: Add missing suspended sensor state translation
  ([`7b07cba`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/7b07cbaa41a4c5f38317c8fab00676c71e6b3431))

- **kajplats**: Simplify initial color overlay sequence
  ([`39d7d93`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/39d7d93b258ae64a2619b7a9117f8e1b1b259603))

- **manifest**: Add mqtt to after_dependencies
  ([`a29fc94`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/a29fc947060d961ff8315a699129f2c9ba119e23))

- **sensor**: Push controller adaptive sensor updates
  ([`c8cae8d`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/c8cae8dda691f7de45d849c77439522ec828c0ed))

- **tests**: Make unit tests deterministic across local and CI
  ([`29f0f1e`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/29f0f1e89925c86fc77953346744368a0cc1aa80))

- **tests**: Patch get_astral_location with return_value to prevent teardown crash
  ([`bda54b6`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/bda54b6f5f64c243aa38c97f44c87ae1b33b1cc9))

- **tests**: Remove incorrect @pytest.mark.asyncio from sync test + add optimized-path regression
  test
  ([`ac28936`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/ac2893641c4ea8bf652c49dc48f7fb122462c7b1))

- **tests**: Use future tick_now to avoid is_transitioning false-positive
  ([`d54a5e9`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/d54a5e9bd44253c210b2fc578394efa2b37dc350))

- **tradfri**: Prevent lights sticking at 1% brightness
  ([`796b4e4`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/796b4e4b5becc9304104ccbfc090383f38804107))

- **tradfri**: Simplify z2m initial turn-on path
  ([`d6d1863`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/d6d18630395b0b933feba4e228954bad4d38f584))

- **tradfri**: Use apply_split instead of two-step turn on
  ([`b22bbba`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/b22bbba78a33e60412926cc6dfcbf62461fc6c56))

- **tradfri-z2m**: Parse YAML-style and flat execute_if_off sensor states
  ([`596dec9`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/596dec92668f23453bff2b2fd2d1d79884dbbe42))

- **translations**: Move common strings to top-level common key
  ([`9567e86`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/9567e86245a41c2676ba14fb7ef069c1a37789bc))

- **workarounds**: Skip color execute_if_off for known unsupported tradfri z2m models
  ([`5fe9aac`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/5fe9aacbb36f0bdbb8fbc6863204cfc0adbbdb5e))

### Chores

- Fix hacs config
  ([`707bb7d`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/707bb7d410ad57b9823e288fe22f0729b9506c46))

- Improve commit style guide
  ([`8de6897`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/8de68972e623d2c2cc64410abeabbb3b69e65f7b))

- Improve log
  ([`6590823`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/6590823517fad344442875d78486cec0171f1476))

- Make dev env setup reproducible
  ([`a55e4dc`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/a55e4dced58a828f1be08729e7c8a3ae78c725e1))

- Raise minimum Home Assistant version to 2026.11.0 (#3)
  ([#3](https://github.com/protyposis/ha-adaptive-lighting-redux/pull/3),
  [`5f4c71f`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/5f4c71f03421606ce20d0c700729c8b7adc1802f))

- Remove .sisyphus from git tracking
  ([`abb9b1d`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/abb9b1d2cabd9db6b2202884fc26c5d52fd63b49))

- Remove devcontainer
  ([`4d0e9f6`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/4d0e9f6889c0f0acc5275d96b46f3656e2fe18f9))

- Update dev env HA version to 2026.6.2
  ([`dca6692`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/dca66929368b7e7f5b1409da0781a64f7ad88cad))

- Update names from previous refactoring
  ([`74c2812`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/74c2812e0269260d5eae6943c54cc55445533d25))

- Update pyright to 1.1.410
  ([`4f4b158`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/4f4b1583b9ee5c05ca948226333a4c129cc8dc48))

- Update tested HA versions in CI
  ([`9a93cb0`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/9a93cb0ac5ecabacadaaa6fa6dfbcd0fab19d518))

- **ci**: Pin third-party actions in ci.yml by commit SHA
  ([`975f45c`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/975f45c5d08c0a773e16160d23bb5c5fe0fa3711))

- **release**: Add CHANGELOG.md skeleton
  ([`0667421`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/066742107b624aaf2051249690c7025062799e83))

- **release**: Configure python-semantic-release
  ([`691d1a0`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/691d1a049f3914e62bb037d133b7a5b4e119c812))

### Continuous Integration

- Add daily sweep workflow for orphaned PR previews
  ([`c3f69e1`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/c3f69e1c723ae1b129ace392a9a62858ba2764d0))

- Add PR doc preview workflow
  ([`ae022b5`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/ae022b5d1ce94747018aa868a07ec89c18219c80))

- Add PR preview release workflow
  ([`7d6f8b0`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/7d6f8b0b832b8909ba679d8f69afb0b79d3cf9a7))

- Deploy docs to gh-pages on stable release
  ([`ab3ffc0`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/ab3ffc07b80186331b1e25231a60f77dd9632233))

- Fix actionlint errors and delete legacy docs.yml
  ([`6a188cc`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/6a188ccdeca038fe7596b77b56bb710b6e050810))

- Fix compatibility with Github Actions
  ([`50fd2a1`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/50fd2a1b04f006e869bb9e95ab3df844b58e0d7b))

- Release after successful main CI
  ([`bcb34e3`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/bcb34e35c44487ddca539adb275c1bc04f19fee4))

- Rename workflows
  ([`8ad04f2`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/8ad04f23c325f8d880e06a924a0ed65d8d3310fd))

- Resolve HA test versions from pytest metadata
  ([`656c2c4`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/656c2c4329446490d7c3f10af7f97b5d8f11a3c1))

- Run HA checks daily on main
  ([`7764e72`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/7764e72dc80ef72c9e194428abca588b37e35674))

- Short descriptions of all workflows
  ([`7999fb5`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/7999fb57b4da919b281f238b028cd1d79d1ea8de))

- Simplify workflow check
  ([`bd69dcd`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/bd69dcddb2ca7502356048a0077b5c0ca58a6354))

- **dev**: Read python version from ha core .python-version
  ([`a85ce17`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/a85ce171af0d76f8e2d26c967107d87824bf9e1f))

### Documentation

- Add agent docs preview instructions
  ([`2b4c9ad`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/2b4c9adf8197a5b41cd576f9394b3372cdc9d93e))

- Add AL comparison page
  ([`6116707`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/611670754c96e5d8aacfc9ae51ca9a12d9784371))

- Add apache 2 license
  ([`ffb3afd`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/ffb3afdb699927eb09b7ac19e54b7ae1cfbdda8d))

- Add my-homeassistant install buttons
  ([`e1d6b5b`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/e1d6b5be4aad53f56c6d4a339cb64aec9c320b69))

- Add release cadence sections
  ([`c99e76d`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/c99e76d452a1fc1bfc99db70cc37290ff4815f49))

- Align user docs with implementation
  ([`3b704b4`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/3b704b4df7cd8276dbbe65f4dc04d3f57b7c7bc7))

- Clarify execute_if_off user instructions
  ([`3e0a09f`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/3e0a09f60c1f8a3554dea0e7620c2ffaeea478ad))

- Fix repo urls
  ([`d0661da`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/d0661dac0caa4be5a252366cf770bd7b88a06c00))

- Generify agent reference
  ([`46529d7`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/46529d7d0ecfe479df5c9ea419907424eb13fe49))

- Manual cleanup
  ([`d277b5c`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/d277b5c28e557b59867ae8e93e67cf3a8ace7a9e))

- Revise agent instructions
  ([`6b85e6e`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/6b85e6e3c90733cdebd50724b21be446a9068a50))

- Update gold-scale-audit
  ([`8cd5626`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/8cd5626e3e73e0f6e3c66fbf17db8a5e6a316518))

- Update workaround implementation descriptions
  ([`6f64701`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/6f647019a843941addb67e61f85330bb1a28b2c0))

- Venv usage instruction
  ([`6a0e7ac`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/6a0e7ac40063234fb8ddb96a418e1ce7ee9da506))

- **agents**: Add API access instructions for dev instance
  ([`e5566de`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/e5566ded34df80ca8ab233c0382ce8873eb12524))

- **agents**: Add test warnings fix requirement to Definition of Done
  ([`6976936`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/697693693876988e362a6fee5ee0b15a4c17fec5))

- **agents**: Compact agent instructions
  ([`046f68b`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/046f68be841b957250036994116fff82d4e7d014))

- **agents**: Document in-flight workaround cancellation contract and 1394 cleanup followup
  ([`45121e1`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/45121e124132e9c5e1d52d6ad1c67da50566a8ec))

- **install**: Add release cadence and preview install sections
  ([`a125201`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/a1252010efb8ecb252c01f0361c474f91cb4b9e7))

- **workarounds**: Align light-control-mode docs with source-of-truth
  ([`1a8517b`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/1a8517b9683706519313ad086c9512b99d731903))

### Features

- Collapse brightness/color curves to circadian-only
  ([`4b6cdef`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/4b6cdefda5bb7a20216c42cb4af8ccbc821b34d2))

- Raise default min brightness from 1% to 15%
  ([`9d078bc`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/9d078bc895616ee44a08856188db9436ef301e6a))

- **ci**: Add manual version bump override to release workflow
  ([`cfb9ed5`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/cfb9ed5e5001ca907f3c9e7f78e3c6f4d845fc43))

- **controller**: Cache shared adaptive values and seed diagnostic sensors at startup
  ([`5be259f`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/5be259fc45fc35f0ad71c37fc8b7e36772b34361))

- **controller**: Wire 5 cancel triggers and supersede orchestration for workaround sequences
  ([`3082bd9`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/3082bd9da764a57c4a36ac77dd9ac806d8116b0d))

- **dispatcher**: Add ManualTransition enum and transition field to ManualStateChanged
  ([`f9c9322`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/f9c932217c70d9a5fa2c542fa5ef025a6a3504b5))

- **docs**: Make Astro base path env-overridable for PR previews
  ([`f0ea18c`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/f0ea18cd1499f2540c9480d3ff258cbc757f34cc))

- **interceptor**: Add supersede paths and thread ManualTransition through manual service calls
  ([`de3c0bd`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/de3c0bdddab2de1faf1064b520c94185ceb4e51b))

- **managed-light**: Add _inflight_task tracking with sync/async cancel and mark_manual bool return
  ([`b263600`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/b263600d049b500adaa40e8e65b01b41f7237821))

- **tradfri-z2m**: Optimize execute-if-off turn-on
  ([`a6b5aeb`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/a6b5aeb9107def1a427adec4d87354ad0560e7c8))

- **turn-on**: Add optional turn-on transition with per-light override
  ([`4677850`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/4677850f2f3ff9f05efa32faa7216efc997664f2))

- **turn-on-transition**: Support fractional-second turn_on_transition values
  ([`8189ecb`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/8189ecb0392c73ae3afc7e3562e3027484165601))

### Performance Improvements

- **controller**: Stop tick timer when controller is disabled
  ([`48a5668`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/48a5668dde154c9024797c600df8509dce5991b4))

- **interceptor**: Avoid copying unmanaged light calls
  ([`a587d1a`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/a587d1a65e7acc98e310dbd01fd808e542c27a8a))

- **tradfri-z2m**: Add O(1) fast path for sensor lookup
  ([`1c6b799`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/1c6b799490dcfa7212afcb21af29a6fc957df81a))

### Refactoring

- Clean up naming
  ([`64e84e2`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/64e84e25456d0dbcc43cc1c51e07bc3ab4b0309d))

- Improve readability
  ([`635a363`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/635a363853c34c98e2710135701da5f44b893fd3))

- Improve variable name
  ([`32782a1`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/32782a1898d900e08e9fcde920c98c5fd8f5d4aa))

- Simplify redundant code paths
  ([`3bbfbbb`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/3bbfbbb75c0bb9ec067828afeb81bb07df40a04a))

- **controller**: Centralize adaptive value suspension
  ([`0e3a789`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/0e3a789a006a5b46f3f7b7a2b434823246e46613))

- **tradfri-z2m**: Add debug logging to trace decision paths
  ([`3d05fb5`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/3d05fb5cd2b63c6c4a6767c5592a3c3e1f542af4))

- **tradfri-z2m**: Remove enable-then-confirm path
  ([`95e5236`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/95e5236e01385b1ccb1fe72370d2fcddbed5a98c))

- **tradfri-z2m**: Robust sensor lookup via device registry, simplify initial path
  ([`27d3fa2`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/27d3fa2224cf81be1d97a068d0d2f22c942cb601))

- **tradfri-z2m**: Simplify async_apply_initial control flow, rename function, minimize logging
  ([`93fa2d4`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/93fa2d45a0b247d9608c68b737f43d133a0a2b99))

- **workarounds**: Collapse Tradfri off-to-on to two-step turn-on
  ([`9eba372`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/9eba3724ae8206484333dedb598b6e11df40c041))

- **workarounds**: Use inheritance across Tradfri variants
  ([`4349055`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/4349055416d85c68fd0fa4e059e4583f1356b920))

### Testing

- **integration**: Add 30h circadian day-cycle black-box test
  ([`5e66f27`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/5e66f27d18bb8905c5b00becc05894318dc2a6ad))

- **integration**: Add 5 end-to-end cancellation scenarios for workaround sequences
  ([`4b61bcc`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/4b61bccf5650e160d21c57f041e27203cb1457a0))

- **integration**: Avoid setup in reconfigure normalization
  ([`6e38346`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/6e383461f485bcf383fdeb16f70c9ad90bf4d8d9))

- **integration**: Remove duplicate state-change event in external turn-on helper
  ([`cc66331`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/cc66331869bb1e1e80291b9d6760885973a43642))

- **integration**: Unload AL entries after each test to stop lingering timers
  ([`5b43a9e`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/5b43a9ea2992cd004e40ba966576fbc308db45f4))

- **integration**: Unload AL entries before cleanup checks
  ([`bc1809b`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/bc1809b715de53aeed22cc3823c477cab3ee3372))

- **workarounds**: Add cancellation unit tests for apply_split and apply_three_call_sequence
  ([`84458bb`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/84458bbf1efdb61bbb89fc2375beb5a872808036))

- **workarounds**: Split tests by plugin module
  ([`bec70d5`](https://github.com/protyposis/ha-adaptive-lighting-redux/commit/bec70d5fddbe1eab936c5f30ec1d9414350526bc))
