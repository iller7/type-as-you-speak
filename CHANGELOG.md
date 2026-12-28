# Changelog

All notable changes to **type-as-you-speak** are documented here. New entries are generated automatically by [release-please](https://github.com/googleapis/release-please) from the Conventional Commit titles of merged pull requests; the same entry becomes the GitHub release notes, so the two never drift. The project follows [Semantic Versioning](https://semver.org/). Do not hand-edit entries above the pre-automation history.

## [0.13.0](https://github.com/iller7/type-as-you-speak/compare/v0.12.0...v0.13.0) (2026-12-28)


### Features

* adaptive status polling in the panel consumers ([#538](https://github.com/iller7/type-as-you-speak/issues/538)) ([9a58cc6](https://github.com/iller7/type-as-you-speak/commit/9a58cc672c31189d8b0c2e587f1e12400fe42bb8)), closes [#440](https://github.com/iller7/type-as-you-speak/issues/440)
* **cleanup:** prefer the hosted pre-converted artifact with local fallback ([#481](https://github.com/iller7/type-as-you-speak/issues/481)) ([#542](https://github.com/iller7/type-as-you-speak/issues/542)) ([8560564](https://github.com/iller7/type-as-you-speak/commit/8560564190178c7866d41f5b1d6953e01a0b6734))
* **cli:** add tays uninstall — route-aware, consented removal ([#558](https://github.com/iller7/type-as-you-speak/issues/558)) ([daa113d](https://github.com/iller7/type-as-you-speak/commit/daa113d66a80a2a9e8067f01fc518387432970f9)), closes [#555](https://github.com/iller7/type-as-you-speak/issues/555)
* **cli:** sectioned, coloured setup/fixer/doctor output ([#552](https://github.com/iller7/type-as-you-speak/issues/552)) ([16522d3](https://github.com/iller7/type-as-you-speak/commit/16522d352e2a5e668aa0408680aa29b0940e268b)), closes [#551](https://github.com/iller7/type-as-you-speak/issues/551)
* **cli:** source-first wiring for every desktop surface ([#469](https://github.com/iller7/type-as-you-speak/issues/469)) ([#540](https://github.com/iller7/type-as-you-speak/issues/540)) ([b23fa76](https://github.com/iller7/type-as-you-speak/commit/b23fa76385b7d4b1790a58bd93ea9aa457a3a5a4))
* **engines:** Cohere Transcribe as a fourth recognition engine ([#691](https://github.com/iller7/type-as-you-speak/issues/691)) ([c7d1e6d](https://github.com/iller7/type-as-you-speak/commit/c7d1e6d35f41ea0bc76fdc6c9d38feea0ec26926)), closes [#690](https://github.com/iller7/type-as-you-speak/issues/690)
* **gpu:** surface the device decision and the dev-route GPU offer ([#648](https://github.com/iller7/type-as-you-speak/issues/648)) ([#657](https://github.com/iller7/type-as-you-speak/issues/657)) ([ab88985](https://github.com/iller7/type-as-you-speak/commit/ab8898556f7c94156183969e56e556c09ddbc10c))
* **gui:** bigger pill, draggable from its whole body ([#676](https://github.com/iller7/type-as-you-speak/issues/676)) ([0d5292e](https://github.com/iller7/type-as-you-speak/commit/0d5292e256b8de2866c55c85bf7a6b8982e2d64d))
* **gui:** centred button icons on the Live row, pill re-iconed, Start/Stop accent→danger ([#689](https://github.com/iller7/type-as-you-speak/issues/689)) ([fbea321](https://github.com/iller7/type-as-you-speak/commit/fbea3218a3ea545e6798b79412989d3b3172fcca)), closes [#688](https://github.com/iller7/type-as-you-speak/issues/688)
* **gui:** Clear control for the displayed transcript ([#673](https://github.com/iller7/type-as-you-speak/issues/673)) ([666542b](https://github.com/iller7/type-as-you-speak/commit/666542baa13c93e9272bd299fc2fa9a40b51ba90))
* **gui:** give the pill and the Monitor the docs illustration's look ([#671](https://github.com/iller7/type-as-you-speak/issues/671)) ([c07d2f6](https://github.com/iller7/type-as-you-speak/commit/c07d2f6f56452d75f78642049acec8d67107b8f4))
* **gui:** History row polish — separators, two-line clamp, hover help, oldest first ([#685](https://github.com/iller7/type-as-you-speak/issues/685)) ([37ac442](https://github.com/iller7/type-as-you-speak/commit/37ac442bdfd0fe3bf58023c62e9820e8e6a1c366)), closes [#683](https://github.com/iller7/type-as-you-speak/issues/683)
* **gui:** history rows become three columns — date, content, actions ([#706](https://github.com/iller7/type-as-you-speak/issues/706)) ([6e8a135](https://github.com/iller7/type-as-you-speak/commit/6e8a135f031ea8a54e67895e3c92869de9b74371)), closes [#702](https://github.com/iller7/type-as-you-speak/issues/702)
* **gui:** Live tab — Show/Hide Pill button, roomier action row, Start/Stop right ([#687](https://github.com/iller7/type-as-you-speak/issues/687)) ([009b6af](https://github.com/iller7/type-as-you-speak/commit/009b6afec29d91bc1fd16150d09967ebfc747898)), closes [#686](https://github.com/iller7/type-as-you-speak/issues/686)
* **gui:** mirror the pill and the Live tab — native chrome, shared action row, double-click toggle ([#684](https://github.com/iller7/type-as-you-speak/issues/684)) ([3f7671f](https://github.com/iller7/type-as-you-speak/commit/3f7671fc24033bcfc8c7d2d094d795b4fea55bfa)), closes [#682](https://github.com/iller7/type-as-you-speak/issues/682)
* **gui:** Monitor polish — History beside Live, icon controls, diamond copy ([#677](https://github.com/iller7/type-as-you-speak/issues/677)) ([32267df](https://github.com/iller7/type-as-you-speak/commit/32267df8f7a620157ca2b4551a804036c7b4d1e9))
* **gui:** per-engine language matrix, engine rows with trade-offs, calmer model-size row ([#694](https://github.com/iller7/type-as-you-speak/issues/694)) ([eb3f8c8](https://github.com/iller7/type-as-you-speak/commit/eb3f8c8812910cce30017496c3f89d362b9f23f8)), closes [#693](https://github.com/iller7/type-as-you-speak/issues/693)
* **gui:** resident and pill toggles, tray History/About, monitor --tab ([#629](https://github.com/iller7/type-as-you-speak/issues/629)) ([49f8f05](https://github.com/iller7/type-as-you-speak/commit/49f8f0560d7764eb2b30c3127d588c4135d2a8d7)), closes [#628](https://github.com/iller7/type-as-you-speak/issues/628)
* **history:** default on, live filterable view with per-entry copy ([#627](https://github.com/iller7/type-as-you-speak/issues/627)) ([9097f8e](https://github.com/iller7/type-as-you-speak/commit/9097f8e5af2dba68c37ed101ed9a87bc1d329832)), closes [#626](https://github.com/iller7/type-as-you-speak/issues/626)
* **pill:** add a close control with a just-this-time / turn-off prompt ([#660](https://github.com/iller7/type-as-you-speak/issues/660)) ([#664](https://github.com/iller7/type-as-you-speak/issues/664)) ([91122b1](https://github.com/iller7/type-as-you-speak/commit/91122b12ea741d67d4d7ac536696ecfb3b8c57ce))
* **pill:** add a copy button for the transcript ([#661](https://github.com/iller7/type-as-you-speak/issues/661)) ([#665](https://github.com/iller7/type-as-you-speak/issues/665)) ([85eaa1e](https://github.com/iller7/type-as-you-speak/commit/85eaa1ece3a33f448a194787b3e295368dc58efb))
* **pill:** floating dictation pill with a processing phase ([#618](https://github.com/iller7/type-as-you-speak/issues/618)) ([0fcd5f0](https://github.com/iller7/type-as-you-speak/commit/0fcd5f09ad1afb6489d4a9cde56673da3fc7c513)), closes [#452](https://github.com/iller7/type-as-you-speak/issues/452)
* **pill:** give the floating pill a lifetime independent of Monitor ([#647](https://github.com/iller7/type-as-you-speak/issues/647)) ([#654](https://github.com/iller7/type-as-you-speak/issues/654)) ([3692576](https://github.com/iller7/type-as-you-speak/commit/3692576923ddfbdca661ffdacd7f9dd10d782453))
* **pill:** show the shared waveform and the full transcript ([#651](https://github.com/iller7/type-as-you-speak/issues/651)) ([#653](https://github.com/iller7/type-as-you-speak/issues/653)) ([0cfca5f](https://github.com/iller7/type-as-you-speak/commit/0cfca5f140572a745624f2e62e63eed0912fea97))
* **readback:** optional speech readback of the last delivered segment ([#544](https://github.com/iller7/type-as-you-speak/issues/544)) ([3e268bc](https://github.com/iller7/type-as-you-speak/commit/3e268bc4b418d2e2be3cf174b1302895e48bf8aa)), closes [#441](https://github.com/iller7/type-as-you-speak/issues/441)
* **resident:** optional holder keeps the ASR engine warm between sessions ([#543](https://github.com/iller7/type-as-you-speak/issues/543)) ([a94c203](https://github.com/iller7/type-as-you-speak/commit/a94c203174f3dd600f5cb2d96822a3141c46e92e))
* **session:** publish a ready state between preparing and listening ([#649](https://github.com/iller7/type-as-you-speak/issues/649)) ([#652](https://github.com/iller7/type-as-you-speak/issues/652)) ([a4c7280](https://github.com/iller7/type-as-you-speak/commit/a4c728080695e4f55ef04c3d0566f64906d84d9a))
* **settings:** reset to first-install defaults with a timestamped backup ([#631](https://github.com/iller7/type-as-you-speak/issues/631)) ([1072c6e](https://github.com/iller7/type-as-you-speak/commit/1072c6e089f0d89ee31efc1eb8e046e1393ed387)), closes [#630](https://github.com/iller7/type-as-you-speak/issues/630)
* **setup:** auto-install the KDE applet / GNOME extension for the detected desktop ([#634](https://github.com/iller7/type-as-you-speak/issues/634)) ([29a4d2a](https://github.com/iller7/type-as-you-speak/commit/29a4d2aa7082d6f895e590132d4f8aabddeebede)), closes [#633](https://github.com/iller7/type-as-you-speak/issues/633)
* **setup:** offer the GPU runtime fix, detect and guide AMD ([#559](https://github.com/iller7/type-as-you-speak/issues/559)) ([#560](https://github.com/iller7/type-as-you-speak/issues/560)) ([f34612f](https://github.com/iller7/type-as-you-speak/commit/f34612f02b4397b9a99050bc81a02a180326fb6c))
* **setup:** seed sample config and hotwords from package data ([#602](https://github.com/iller7/type-as-you-speak/issues/602)) ([44afd51](https://github.com/iller7/type-as-you-speak/commit/44afd514dfa268b00d2ebed27742a089e26dad0f)), closes [#580](https://github.com/iller7/type-as-you-speak/issues/580)
* **texthook:** configurable timeout bound and allowlisted child environment ([#456](https://github.com/iller7/type-as-you-speak/issues/456)) ([#541](https://github.com/iller7/type-as-you-speak/issues/541)) ([d62dfed](https://github.com/iller7/type-as-you-speak/commit/d62dfed3d99423c81af46a334747a0996a8171da))
* the action row's icons are the maintainer's pick, Stop in amber ([#717](https://github.com/iller7/type-as-you-speak/issues/717)) ([64d5eb7](https://github.com/iller7/type-as-you-speak/commit/64d5eb72d71d0363a00683026abf13a015d0a8b6)), closes [#714](https://github.com/iller7/type-as-you-speak/issues/714) [#715](https://github.com/iller7/type-as-you-speak/issues/715)


### Bug Fixes

* **about:** state uninstall is terminal-only instead of implying a GUI action ([#632](https://github.com/iller7/type-as-you-speak/issues/632)) ([#640](https://github.com/iller7/type-as-you-speak/issues/640)) ([59a80ce](https://github.com/iller7/type-as-you-speak/commit/59a80ce9c7971aaef9bceb6ac6a5a51fb5e3aa4b))
* **autostart:** resolve the entry writers through the stable launcher ([#568](https://github.com/iller7/type-as-you-speak/issues/568)) ([2dfd06e](https://github.com/iller7/type-as-you-speak/commit/2dfd06e682653c6e6b088e61817cdefd66707b47)), closes [#565](https://github.com/iller7/type-as-you-speak/issues/565)
* complete the input stack from setup, doctor and the installer with consent ([#550](https://github.com/iller7/type-as-you-speak/issues/550)) ([c19bf7d](https://github.com/iller7/type-as-you-speak/commit/c19bf7d0c2166e075199bf18d69dff44901e60e7)), closes [#548](https://github.com/iller7/type-as-you-speak/issues/548)
* **config:** add debug_head to the shipped sample configuration ([#613](https://github.com/iller7/type-as-you-speak/issues/613)) ([36ca929](https://github.com/iller7/type-as-you-speak/commit/36ca9293cd253ad733987e8384448005c466561f)), closes [#588](https://github.com/iller7/type-as-you-speak/issues/588)
* **docs-build:** surface the Ruby/Bundler prerequisite and offer a consent-gated install ([#669](https://github.com/iller7/type-as-you-speak/issues/669)) ([#670](https://github.com/iller7/type-as-you-speak/issues/670)) ([f62751f](https://github.com/iller7/type-as-you-speak/commit/f62751fd2838590fffe82db85fd3addd15e9c5e2))
* **docs:** make translation staleness content-aware and report all site errors ([#612](https://github.com/iller7/type-as-you-speak/issues/612)) ([125ef69](https://github.com/iller7/type-as-you-speak/commit/125ef691dc1f8d809681328e3dad6510bbfbc92e)), closes [#591](https://github.com/iller7/type-as-you-speak/issues/591)
* **doctor:** keybind hint points at the Launcher section when no tays resolves ([#625](https://github.com/iller7/type-as-you-speak/issues/625)) ([cdf9cb9](https://github.com/iller7/type-as-you-speak/commit/cdf9cb94383a4341af881c747bb67d96c7cacfd3)), closes [#624](https://github.com/iller7/type-as-you-speak/issues/624)
* drain-buffer backpressure instead of fatal capture overrun ([#718](https://github.com/iller7/type-as-you-speak/issues/718)) ([1485498](https://github.com/iller7/type-as-you-speak/commit/148549894948d71524ba601af1332cbd3dee9480)), closes [#635](https://github.com/iller7/type-as-you-speak/issues/635)
* **gpu:** refuse to install unpinned CUDA wheels when no uv.lock is reachable ([#598](https://github.com/iller7/type-as-you-speak/issues/598)) ([26b4e2d](https://github.com/iller7/type-as-you-speak/commit/26b4e2da0475e920b625a1ba849537da143977f8)), closes [#574](https://github.com/iller7/type-as-you-speak/issues/574)
* **gpu:** revive the AMD probe's rocm-smi read; prefer the lspci bracket name ([#564](https://github.com/iller7/type-as-you-speak/issues/564)) ([3027b8a](https://github.com/iller7/type-as-you-speak/commit/3027b8abab50e5428aec3993cc8a975ad89775ae)), closes [#563](https://github.com/iller7/type-as-you-speak/issues/563)
* **gui:** coalesce the history row re-clamp into one pass per burst ([#704](https://github.com/iller7/type-as-you-speak/issues/704)) ([1260d84](https://github.com/iller7/type-as-you-speak/commit/1260d84884024950d85849942460041351735eb3))
* **gui:** run Start/Stop/Cancel and tray launch off the UI thread ([#600](https://github.com/iller7/type-as-you-speak/issues/600)) ([8739be6](https://github.com/iller7/type-as-you-speak/commit/8739be6df356eead2e0deb6857bd0156fd982648)), closes [#582](https://github.com/iller7/type-as-you-speak/issues/582)
* **gui:** saving settings creates the voice-commands file it points at ([#720](https://github.com/iller7/type-as-you-speak/issues/720)) ([08c3003](https://github.com/iller7/type-as-you-speak/commit/08c3003617d83644e11abe8c1c8abb43275df812)), closes [#719](https://github.com/iller7/type-as-you-speak/issues/719)
* **gui:** the engine list follows its order rule — the default leads, Cohere second ([#707](https://github.com/iller7/type-as-you-speak/issues/707)) ([9bd4116](https://github.com/iller7/type-as-you-speak/commit/9bd4116fa82eee1f3ce5a76564cbe7d9e5321eb3))
* **gui:** the pill's action row mirrors the Live tab — placement and idle Start ([#705](https://github.com/iller7/type-as-you-speak/issues/705)) ([470825e](https://github.com/iller7/type-as-you-speak/commit/470825e61f1554b02e2edd69b2445ee896d49c3a)), closes [#703](https://github.com/iller7/type-as-you-speak/issues/703)
* **help:** name the panel add-on in the setup summary ([#636](https://github.com/iller7/type-as-you-speak/issues/636)) ([407e8f0](https://github.com/iller7/type-as-you-speak/commit/407e8f06423d122e3d484cfd1883c821e2e51d37))
* **install:** verify the stable tays launcher instead of assuming it ([#620](https://github.com/iller7/type-as-you-speak/issues/620)) ([bcafd53](https://github.com/iller7/type-as-you-speak/commit/bcafd53c5d6a6a0727dc9f675875e3283513b0d4)), closes [#619](https://github.com/iller7/type-as-you-speak/issues/619)
* **keybind:** record the instructed dictation command; doctor names a dead launcher ([#567](https://github.com/iller7/type-as-you-speak/issues/567)) ([38972ad](https://github.com/iller7/type-as-you-speak/commit/38972adea17cf304a5a42101aa7679bbee69fcd1)), closes [#566](https://github.com/iller7/type-as-you-speak/issues/566)
* **keybind:** record the push-to-talk press leg as the instructed binding ([#593](https://github.com/iller7/type-as-you-speak/issues/593)) ([bb8277d](https://github.com/iller7/type-as-you-speak/commit/bb8277d2c8c8869be991e8b1ed4e2491640ff380)), closes [#576](https://github.com/iller7/type-as-you-speak/issues/576)
* **models:** keep inference loads cache-only when strict_offline is off ([#592](https://github.com/iller7/type-as-you-speak/issues/592)) ([311c848](https://github.com/iller7/type-as-you-speak/commit/311c84854d8d2c95ca1d1af93ce5e9b84638c230)), closes [#572](https://github.com/iller7/type-as-you-speak/issues/572)
* **panel:** resolve launchers stable-first in the applet and extension ([#605](https://github.com/iller7/type-as-you-speak/issues/605)) ([1d56e82](https://github.com/iller7/type-as-you-speak/commit/1d56e8236a466865e5877229e7a4146420124553)), closes [#577](https://github.com/iller7/type-as-you-speak/issues/577)
* **pill:** end the pill process on close so it returns next dictation ([#659](https://github.com/iller7/type-as-you-speak/issues/659)) ([#662](https://github.com/iller7/type-as-you-speak/issues/662)) ([e2d3f2d](https://github.com/iller7/type-as-you-speak/commit/e2d3f2d5982d4df8528381a5777876e0364c67d8))
* **release:** point release-please extra-files at the moved metadata files ([#644](https://github.com/iller7/type-as-you-speak/issues/644)) ([9ffe513](https://github.com/iller7/type-as-you-speak/commit/9ffe5131252c46465ba3be7a72b6ac0209c02314))
* **session:** flip to listening only on the first VAD-positive chunk ([#616](https://github.com/iller7/type-as-you-speak/issues/616)) ([e623aea](https://github.com/iller7/type-as-you-speak/commit/e623aea0db167e00e11a2d42d165b07f1b88a103)), closes [#579](https://github.com/iller7/type-as-you-speak/issues/579)
* **session:** ignore an overrun flagged only while closing after a stop ([#623](https://github.com/iller7/type-as-you-speak/issues/623)) ([7418ffc](https://github.com/iller7/type-as-you-speak/commit/7418ffc5f99dee4d8b50510064f9d2b1f24f1590)), closes [#622](https://github.com/iller7/type-as-you-speak/issues/622)
* **session:** pad the warm VAD loop to Silero frame multiples ([#645](https://github.com/iller7/type-as-you-speak/issues/645)) ([#646](https://github.com/iller7/type-as-you-speak/issues/646)) ([9f4641b](https://github.com/iller7/type-as-you-speak/commit/9f4641b676ad2c3a1b78fbcc3435ddf4c16cb9dc))
* **setup:** propagate fixer results so a failed fix exits non-zero ([#595](https://github.com/iller7/type-as-you-speak/issues/595)) ([ea8a558](https://github.com/iller7/type-as-you-speak/commit/ea8a55825a9f083bbbb4f13b9a670a7a93959bee)), closes [#575](https://github.com/iller7/type-as-you-speak/issues/575)
* **setup:** prove the installed GPU runtime loads, not just that files exist ([#562](https://github.com/iller7/type-as-you-speak/issues/562)) ([4258a0f](https://github.com/iller7/type-as-you-speak/commit/4258a0f1d404cf9eb494022e53cad4b6125da4f2)), closes [#561](https://github.com/iller7/type-as-you-speak/issues/561)
* **setup:** skip desktop entries when the gui extra is absent ([#614](https://github.com/iller7/type-as-you-speak/issues/614)) ([ee9074c](https://github.com/iller7/type-as-you-speak/commit/ee9074cf334511b624652472e147e2652e06e272)), closes [#590](https://github.com/iller7/type-as-you-speak/issues/590)
* **setup:** write the stable launcher from a dev checkout ([#638](https://github.com/iller7/type-as-you-speak/issues/638)) ([#639](https://github.com/iller7/type-as-you-speak/issues/639)) ([2b473cd](https://github.com/iller7/type-as-you-speak/commit/2b473cd07cb7cd64b00f24b191fc1f76bd52cf73))
* validate GPU candidates with a real decode so missing CUDA runtime libraries fail honestly ([#553](https://github.com/iller7/type-as-you-speak/issues/553)) ([#554](https://github.com/iller7/type-as-you-speak/issues/554)) ([95cecd8](https://github.com/iller7/type-as-you-speak/commit/95cecd86d3cc0f9ab86eb00aa05e64eba66d56f2))


### Documentation

* add AppStream screenshot and README image ([#433](https://github.com/iller7/type-as-you-speak/issues/433)) ([#643](https://github.com/iller7/type-as-you-speak/issues/643)) ([552e87d](https://github.com/iller7/type-as-you-speak/commit/552e87d0abfc5401b512b545a9121346d5f60d46))
* fix developing index, man-page engines and setup commands ([#611](https://github.com/iller7/type-as-you-speak/issues/611)) ([6c83b35](https://github.com/iller7/type-as-you-speak/commit/6c83b35a738e6be5c1254889e73d745c760f36e6)), closes [#586](https://github.com/iller7/type-as-you-speak/issues/586)
* **fr:** sync privacy readback bullet — the overrun gate is gone ([#722](https://github.com/iller7/type-as-you-speak/issues/722)) ([#725](https://github.com/iller7/type-as-you-speak/issues/725)) ([a992875](https://github.com/iller7/type-as-you-speak/commit/a992875a4d999398df9fa9708e092f0331bdbd01))
* **fr:** sync the developing index with the English source ([#656](https://github.com/iller7/type-as-you-speak/issues/656)) ([#658](https://github.com/iller7/type-as-you-speak/issues/658)) ([952a27c](https://github.com/iller7/type-as-you-speak/commit/952a27c10ead9414d322efd5f2ba24c3e76dd9b5))
* **install:** document removing the source installation ([#549](https://github.com/iller7/type-as-you-speak/issues/549)) ([d4e6fb6](https://github.com/iller7/type-as-you-speak/commit/d4e6fb63827fe91b0285ff1807b4e601dd6a4fdf)), closes [#547](https://github.com/iller7/type-as-you-speak/issues/547)
* list every DICTATE_* override in the generated reference ([#615](https://github.com/iller7/type-as-you-speak/issues/615)) ([23df60c](https://github.com/iller7/type-as-you-speak/commit/23df60cf1e0a65ab82c5d64a49a748d6671ce209)), closes [#589](https://github.com/iller7/type-as-you-speak/issues/589)
* **pill:** explain Wayland stacking and the desktop keep-above path ([#650](https://github.com/iller7/type-as-you-speak/issues/650)) ([#655](https://github.com/iller7/type-as-you-speak/issues/655)) ([ed1b693](https://github.com/iller7/type-as-you-speak/commit/ed1b693d64a5a476ec80219389a48a09d4630e66))
* pin tays start as idempotent — exit 0 when already running ([#617](https://github.com/iller7/type-as-you-speak/issues/617)) ([203bea3](https://github.com/iller7/type-as-you-speak/commit/203bea3215b21c93f3cbfdf5f22de88034bfaa61)), closes [#587](https://github.com/iller7/type-as-you-speak/issues/587)
* reword the signal message so the sequence diagram parses ([#723](https://github.com/iller7/type-as-you-speak/issues/723)) ([175b7f6](https://github.com/iller7/type-as-you-speak/commit/175b7f6f9990cd1715e86f4e5b6822a5fabeaa1d)), closes [#666](https://github.com/iller7/type-as-you-speak/issues/666)
* **site:** theme the docs on Catppuccin Latte and Mocha ([#663](https://github.com/iller7/type-as-you-speak/issues/663)) ([#668](https://github.com/iller7/type-as-you-speak/issues/668)) ([910f6cb](https://github.com/iller7/type-as-you-speak/commit/910f6cbc2b4b4a10fe2bfc23d27300efdcc026d6))
* stop describing closed [#8](https://github.com/iller7/type-as-you-speak/issues/8) as open hardware QA (en/fr) ([#557](https://github.com/iller7/type-as-you-speak/issues/557)) ([d91ec4c](https://github.com/iller7/type-as-you-speak/commit/d91ec4c90e748fb2afc2482f0ddae9f58b908bc6)), closes [#556](https://github.com/iller7/type-as-you-speak/issues/556)

## [0.12.0](https://github.com/iller7/type-as-you-speak/compare/v0.11.1...v0.12.0) (2026-12-23)


### Features

* **cancel:** abort and discard a running dictation session ([#458](https://github.com/iller7/type-as-you-speak/issues/458)) ([#464](https://github.com/iller7/type-as-you-speak/issues/464)) ([b34d2f0](https://github.com/iller7/type-as-you-speak/commit/b34d2f09a596d0fc28089c51031bfa150f60ce5b))
* **cleanup:** session-end local-model transcript pass ([#455](https://github.com/iller7/type-as-you-speak/issues/455)) ([#483](https://github.com/iller7/type-as-you-speak/issues/483)) ([b357c76](https://github.com/iller7/type-as-you-speak/commit/b357c76daa7660c7569851945ded9f75c6406a71)), closes [#487](https://github.com/iller7/type-as-you-speak/issues/487)
* **cli:** opt-in bash and zsh shell completion ([#515](https://github.com/iller7/type-as-you-speak/issues/515)) ([#527](https://github.com/iller7/type-as-you-speak/issues/527)) ([7c5a400](https://github.com/iller7/type-as-you-speak/commit/7c5a40010306240539b78e7c86c427a405616f73))
* **devices:** select the capture device — tays devices, input_device config, GUI picker ([#496](https://github.com/iller7/type-as-you-speak/issues/496)) ([5cd6f9f](https://github.com/iller7/type-as-you-speak/commit/5cd6f9f91bb68794600904417f6628f2f114c22a)), closes [#431](https://github.com/iller7/type-as-you-speak/issues/431)
* **doctor:** configuration warnings and a read-only tays doctor report ([#436](https://github.com/iller7/type-as-you-speak/issues/436)) ([#497](https://github.com/iller7/type-as-you-speak/issues/497)) ([f7e3c84](https://github.com/iller7/type-as-you-speak/commit/f7e3c841da8a6b372d88db76a8477987d65712cd))
* **gnome:** add GNOME Shell panel extension ([#415](https://github.com/iller7/type-as-you-speak/issues/415)) ([b51abc2](https://github.com/iller7/type-as-you-speak/commit/b51abc24e87c383a1299e6732135d97e8d576e18))
* **gnome:** offer the installation page from the menu when the app is missing ([#421](https://github.com/iller7/type-as-you-speak/issues/421)) ([089fb9b](https://github.com/iller7/type-as-you-speak/commit/089fb9b822612c4858a8abd89af50160edce30a6))
* **history:** add opt-in local transcript history with review and deletion controls ([#494](https://github.com/iller7/type-as-you-speak/issues/494)) ([eae28bc](https://github.com/iller7/type-as-you-speak/commit/eae28bc0a9761533c88b7a0141154125bb35690a)), closes [#409](https://github.com/iller7/type-as-you-speak/issues/409)
* **installer:** offer to install missing OS packages with consent ([#419](https://github.com/iller7/type-as-you-speak/issues/419)) ([7b5b834](https://github.com/iller7/type-as-you-speak/commit/7b5b834cc3c26b875e1b6ad90a4dd4e5f2ff157b))
* **keybind:** optional push-to-talk start/stop pair ([#516](https://github.com/iller7/type-as-you-speak/issues/516)) ([3220b44](https://github.com/iller7/type-as-you-speak/commit/3220b446e3237d9b29299b1bc5f41d06e4efce55))
* **logs:** add tays logs for the bounded session log ([#439](https://github.com/iller7/type-as-you-speak/issues/439)) ([#502](https://github.com/iller7/type-as-you-speak/issues/502)) ([c2657d2](https://github.com/iller7/type-as-you-speak/commit/c2657d2a03debb0be192a794b76850cd571fb549))
* **review:** hold dictation for review, insert once ([#459](https://github.com/iller7/type-as-you-speak/issues/459)) ([#461](https://github.com/iller7/type-as-you-speak/issues/461)) ([1a3c520](https://github.com/iller7/type-as-you-speak/commit/1a3c520863076c812c9bc4a16f6be80f481edf71))
* **session:** add always-on voice commands for editing and formatting ([#430](https://github.com/iller7/type-as-you-speak/issues/430)) ([#528](https://github.com/iller7/type-as-you-speak/issues/528)) ([e28a8da](https://github.com/iller7/type-as-you-speak/commit/e28a8da5c618e0a96de829fb85c1b2a4f749365f))
* **session:** finalise the whole transcript before the end-of-session replace ([#468](https://github.com/iller7/type-as-you-speak/issues/468)) ([#476](https://github.com/iller7/type-as-you-speak/issues/476)) ([f8376eb](https://github.com/iller7/type-as-you-speak/commit/f8376eb20ad401814f8d08d4f650aa8b613df8b8))
* **session:** replace the typed span with the finalised transcript at end ([#468](https://github.com/iller7/type-as-you-speak/issues/468)) ([#473](https://github.com/iller7/type-as-you-speak/issues/473)) ([1d059ad](https://github.com/iller7/type-as-you-speak/commit/1d059adbcafee35b2f8672c02596f50a0bcdd05b))
* **settings:** cleanup-model download row in Corrections, gated while disabled ([#480](https://github.com/iller7/type-as-you-speak/issues/480)) ([#517](https://github.com/iller7/type-as-you-speak/issues/517)) ([fb3dfa8](https://github.com/iller7/type-as-you-speak/commit/fb3dfa8e25d107db0457f8b1157855ba8195e7e8))
* **texthook:** optional user text hook rewriting dictation before injection ([#456](https://github.com/iller7/type-as-you-speak/issues/456)) ([#529](https://github.com/iller7/type-as-you-speak/issues/529)) ([67512cd](https://github.com/iller7/type-as-you-speak/commit/67512cd7546220aada92b84eed4114057504c84f))
* **text:** opt-in tier-1 dictation cleanup — fillers and self-corrections ([#454](https://github.com/iller7/type-as-you-speak/issues/454)) ([#460](https://github.com/iller7/type-as-you-speak/issues/460)) ([cdad405](https://github.com/iller7/type-as-you-speak/commit/cdad405e6f0ef2f4de7195cf2d8872154dd3cc21))
* **text:** post-transcription replacements — user substitution table ([#457](https://github.com/iller7/type-as-you-speak/issues/457)) ([#462](https://github.com/iller7/type-as-you-speak/issues/462)) ([2161dbc](https://github.com/iller7/type-as-you-speak/commit/2161dbce92c9366dec5bc827aacaa8d66252ffaf))


### Bug Fixes

* **applet:** render the popup's failure reason and version corner ([#416](https://github.com/iller7/type-as-you-speak/issues/416)) ([#498](https://github.com/iller7/type-as-you-speak/issues/498)) ([00752b6](https://github.com/iller7/type-as-you-speak/commit/00752b6ca1ab72f5dff1e5603b851bfee19981f5))
* convert the cleanup model to a CPU-native int8 form ([#488](https://github.com/iller7/type-as-you-speak/issues/488)) ([#505](https://github.com/iller7/type-as-you-speak/issues/505)) ([8316416](https://github.com/iller7/type-as-you-speak/commit/8316416ce1274b46260d2865e6b0c508daacbe34))
* drop a tail-recovery re-echo of already-committed text ([#475](https://github.com/iller7/type-as-you-speak/issues/475)) ([d205dea](https://github.com/iller7/type-as-you-speak/commit/d205dea1442defc10544ad473d64f96556007334)), closes [#474](https://github.com/iller7/type-as-you-speak/issues/474)
* resolve the keybind launcher to one that exists, or warn plainly ([#504](https://github.com/iller7/type-as-you-speak/issues/504)) ([9e8296e](https://github.com/iller7/type-as-you-speak/commit/9e8296e7361eb98ed5952077e5581a2874d99470)), closes [#489](https://github.com/iller7/type-as-you-speak/issues/489)
* **session:** honest typed-vs-copied reporting and startup warnings for missing output tools ([#422](https://github.com/iller7/type-as-you-speak/issues/422)) ([03989a0](https://github.com/iller7/type-as-you-speak/commit/03989a0775b68ebd868f9005c2b5614403868450)), closes [#418](https://github.com/iller7/type-as-you-speak/issues/418)
* **session:** re-hear the committed region tail at commit boundaries ([#448](https://github.com/iller7/type-as-you-speak/issues/448)) ([#467](https://github.com/iller7/type-as-you-speak/issues/467)) ([fa609cd](https://github.com/iller7/type-as-you-speak/commit/fa609cd1814444f753b8f710e80d3ad98cb6408a))
* **settings:** degrade the cleanup row when the model cache cannot be located ([#530](https://github.com/iller7/type-as-you-speak/issues/530)) ([#533](https://github.com/iller7/type-as-you-speak/issues/533)) ([0945b28](https://github.com/iller7/type-as-you-speak/commit/0945b284ec59281835334c6fbf08c8a888c01182))
* **settings:** keep mid-line '#' in rules and substitution lines ([#463](https://github.com/iller7/type-as-you-speak/issues/463)) ([#465](https://github.com/iller7/type-as-you-speak/issues/465)) ([31c0aa5](https://github.com/iller7/type-as-you-speak/commit/31c0aa570158417d613b63d1aa5471068fc4379d))
* **setup:** report missing engine tools instead of an all-clear ([#447](https://github.com/iller7/type-as-you-speak/issues/447)) ([45dbd66](https://github.com/iller7/type-as-you-speak/commit/45dbd66adc917cbfe9249899573c4d743112dbcf)), closes [#446](https://github.com/iller7/type-as-you-speak/issues/446)
* **text:** judge every decoded word against continuous VAD evidence ([#470](https://github.com/iller7/type-as-you-speak/issues/470)) ([#493](https://github.com/iller7/type-as-you-speak/issues/493)) ([00bf42e](https://github.com/iller7/type-as-you-speak/commit/00bf42ee4ed0755bcec18295a07d9e919b60891d))
* **tray:** reword the settings tip to the tray that exists ([#453](https://github.com/iller7/type-as-you-speak/issues/453)) ([#492](https://github.com/iller7/type-as-you-speak/issues/492)) ([ef4951b](https://github.com/iller7/type-as-you-speak/commit/ef4951bbdc3a74a52d619dcc72670140a9a06e40))
* **typing:** preserve and restore the clipboard around fallback delivery ([a4a5f52](https://github.com/iller7/type-as-you-speak/commit/a4a5f52840ed0a9c645f956231414a8067b2818e)), closes [#429](https://github.com/iller7/type-as-you-speak/issues/429)
* **typing:** ship type_ms = 10 as the first-install default ([#451](https://github.com/iller7/type-as-you-speak/issues/451)) ([0291b98](https://github.com/iller7/type-as-you-speak/commit/0291b98cb47833ff6c8e83da979db6d71a0b0565)), closes [#449](https://github.com/iller7/type-as-you-speak/issues/449)


### Documentation

* **contributor-setup:** fetch the configured model in the dev quickstart ([#486](https://github.com/iller7/type-as-you-speak/issues/486)) ([68d8c87](https://github.com/iller7/type-as-you-speak/commit/68d8c87ba8cae33ab4f3b8e9b7f8cbb1c9a65dff)), closes [#485](https://github.com/iller7/type-as-you-speak/issues/485)
* **man:** document tays download --cleanup and pin every CLI flag in the man-page test ([#518](https://github.com/iller7/type-as-you-speak/issues/518)) ([9259bd7](https://github.com/iller7/type-as-you-speak/commit/9259bd7073d17ca447c8f6e7449051a8402ffa0b)), closes [#506](https://github.com/iller7/type-as-you-speak/issues/506)
* render all diagrams as themed, legible Mermaid blocks ([#444](https://github.com/iller7/type-as-you-speak/issues/444)) ([2615516](https://github.com/iller7/type-as-you-speak/commit/2615516cec53494815391a25f38605fa6d0df607)), closes [#443](https://github.com/iller7/type-as-you-speak/issues/443) [#445](https://github.com/iller7/type-as-you-speak/issues/445)

## [0.11.1](https://github.com/iller7/type-as-you-speak/compare/v0.11.0...v0.11.1) (2026-12-21)


### Bug Fixes

* **audio:** restore the original output and reap FFmpeg on shutdown ([#390](https://github.com/iller7/type-as-you-speak/issues/390)) ([fdca006](https://github.com/iller7/type-as-you-speak/commit/fdca00666c9b00368cc814ac8cd3721ebab0baf9))
* **gui:** restore Tab navigation in Corrections and label file controls ([#386](https://github.com/iller7/type-as-you-speak/issues/386)) ([b65418e](https://github.com/iller7/type-as-you-speak/commit/b65418e96d25f83009fef861d2db5c500e7082d3))
* **installer:** clarify the Python version gate message ([#405](https://github.com/iller7/type-as-you-speak/issues/405)) ([5bdbb96](https://github.com/iller7/type-as-you-speak/commit/5bdbb96f87e115914a5f4d9fcc875eff4bf880a7))
* **installer:** protect source upgrades and preserve desktop preferences ([#391](https://github.com/iller7/type-as-you-speak/issues/391)) ([97ab6e7](https://github.com/iller7/type-as-you-speak/commit/97ab6e7d2bce5349e96606d5cd17d59ca881ebd1))
* **installer:** use POSIX cp -R for the applet copy ([#398](https://github.com/iller7/type-as-you-speak/issues/398)) ([5059732](https://github.com/iller7/type-as-you-speak/commit/5059732bf7ce0d56d515c3e85738b7b2f9513e9f))


### Documentation

* lead the hero with the AI voice dictation keyword ([#408](https://github.com/iller7/type-as-you-speak/issues/408)) ([e990eca](https://github.com/iller7/type-as-you-speak/commit/e990ecae538829243574c876e6f1bcff8bdbd434))
* retire pre-v1 Windows/macOS and cloud-service references ([#404](https://github.com/iller7/type-as-you-speak/issues/404)) ([06a718a](https://github.com/iller7/type-as-you-speak/commit/06a718a6b33c659ba6faa15001ab6282f0148317)), closes [#402](https://github.com/iller7/type-as-you-speak/issues/402)
* reword the public descriptions to lead with the speak loop ([#407](https://github.com/iller7/type-as-you-speak/issues/407)) ([a07373d](https://github.com/iller7/type-as-you-speak/commit/a07373d5c5e03af076783caf8ec2ef60d9f6cad5)), closes [#406](https://github.com/iller7/type-as-you-speak/issues/406)

## [0.11.0](https://github.com/iller7/type-as-you-speak/compare/v0.10.0...v0.11.0) (2026-12-16)


### Features

* **docs:** complete the French wave — every English page translated ([#324](https://github.com/iller7/type-as-you-speak/issues/324)) ([7ff0949](https://github.com/iller7/type-as-you-speak/commit/7ff0949246fb408493dbe0fc656f15e7e4642205))
* **docs:** one-job pages and a readability pass across the docs site ([#323](https://github.com/iller7/type-as-you-speak/issues/323)) ([dbcd984](https://github.com/iller7/type-as-you-speak/commit/dbcd984c7962d3a4c2f825d321f9150147d401c6)), closes [#322](https://github.com/iller7/type-as-you-speak/issues/322)
* **docs:** site infrastructure for multilingual docs and a French pilot ([#320](https://github.com/iller7/type-as-you-speak/issues/320)) ([f66ad6a](https://github.com/iller7/type-as-you-speak/commit/f66ad6ab12c11b333b843fcd66ad61579db4b8f8))
* **docs:** user-first docs IA and an unofficial Arch build guide ([#321](https://github.com/iller7/type-as-you-speak/issues/321)) ([f3cb137](https://github.com/iller7/type-as-you-speak/commit/f3cb137eda91553ca2bda2a0d14ecf9187391fb5))
* **engine:** Parakeet TDT as the third dictation engine ([#316](https://github.com/iller7/type-as-you-speak/issues/316)) ([e4e28f2](https://github.com/iller7/type-as-you-speak/commit/e4e28f29fa2f72f0e90acb88a26a56dac6442f73))
* **gui:** first-run guidance and the [#288](https://github.com/iller7/type-as-you-speak/issues/288) walk's fixes ([#317](https://github.com/iller7/type-as-you-speak/issues/317)) ([05b9a31](https://github.com/iller7/type-as-you-speak/commit/05b9a31e47faeddec4316d684ccf1c0fbc802bb9))
* **gui:** the About page's command table is inspectable ([#319](https://github.com/iller7/type-as-you-speak/issues/319)) ([4957b67](https://github.com/iller7/type-as-you-speak/commit/4957b6722338380d5c060ec68021425503bb00ef))
* **installer:** preview and prune unused source environments ([#313](https://github.com/iller7/type-as-you-speak/issues/313)) ([176eb95](https://github.com/iller7/type-as-you-speak/commit/176eb955cef98ea7a86b4eab6109a46be7dd1925))


### Bug Fixes

* **arch:** build the verified release sdist and test the installed package ([#373](https://github.com/iller7/type-as-you-speak/issues/373)) ([e1d3efa](https://github.com/iller7/type-as-you-speak/commit/e1d3efaecdf171accb9d858dfbb03653fd1d6038)), closes [#325](https://github.com/iller7/type-as-you-speak/issues/325)
* **audio:** avoid redundant chunk copies and per-sample Python overhead ([#366](https://github.com/iller7/type-as-you-speak/issues/366)) ([615b086](https://github.com/iller7/type-as-you-speak/commit/615b086f28fa7cfbdf10a461e5c1a0fb31ce8923))
* **desktop:** stop spawning a process for each Plasma meter update ([#367](https://github.com/iller7/type-as-you-speak/issues/367)) ([f935f2e](https://github.com/iller7/type-as-you-speak/commit/f935f2e5318621eb718dfc2192f1b5a62a6f7348))
* **docs:** verify translation freshness against full history ([#352](https://github.com/iller7/type-as-you-speak/issues/352)) ([cc2e266](https://github.com/iller7/type-as-you-speak/commit/cc2e2662df1bd3e8161455a43ae3f165b686d0ea)), closes [#345](https://github.com/iller7/type-as-you-speak/issues/345)
* **installer:** recover interrupted source environment switches ([#312](https://github.com/iller7/type-as-you-speak/issues/312)) ([ed0cc89](https://github.com/iller7/type-as-you-speak/commit/ed0cc897e969525181742edd111d65afef257ef4))
* **packaging:** retain and verify bundled dependency notices ([#303](https://github.com/iller7/type-as-you-speak/issues/303)) ([9fd7e07](https://github.com/iller7/type-as-you-speak/commit/9fd7e079d71497330c4f4608124ba9f0b45a0e11))
* **packaging:** use system FFmpeg instead of bundled codecs ([6a34eb7](https://github.com/iller7/type-as-you-speak/commit/6a34eb761a2ad8a09522a491f1a2e98b6c86889e))
* **recognition:** confirm words in order before typing ([#351](https://github.com/iller7/type-as-you-speak/issues/351)) ([666c888](https://github.com/iller7/type-as-you-speak/commit/666c888606a2e074671351469c12931f0ab7cd30)), closes [#336](https://github.com/iller7/type-as-you-speak/issues/336)
* **recognition:** report audio gaps and sanitise backend failures ([#350](https://github.com/iller7/type-as-you-speak/issues/350)) ([fd39038](https://github.com/iller7/type-as-you-speak/commit/fd3903814533897712448fddb91795ebd0baeef9)), closes [#333](https://github.com/iller7/type-as-you-speak/issues/333) [#335](https://github.com/iller7/type-as-you-speak/issues/335)
* **recognition:** report the CPU device only after the model loads ([#372](https://github.com/iller7/type-as-you-speak/issues/372)) ([fc836fa](https://github.com/iller7/type-as-you-speak/commit/fc836fa745dbf59acec17800ec5b37b6e5b10725)), closes [#347](https://github.com/iller7/type-as-you-speak/issues/347)
* **release:** preserve partial issue links and version AppStream notes ([#310](https://github.com/iller7/type-as-you-speak/issues/310)) ([17c39e6](https://github.com/iller7/type-as-you-speak/commit/17c39e63a13a614256637ee9993e8cf88838a418))
* **session:** record a payload-free crash fingerprint in the private log ([#382](https://github.com/iller7/type-as-you-speak/issues/382)) ([ba99f5b](https://github.com/iller7/type-as-you-speak/commit/ba99f5b8697fc8a19b653efa4501820c61476b0b)), closes [#378](https://github.com/iller7/type-as-you-speak/issues/378)
* **session:** verify shutdown ownership and preserve offline and audio settings ([#349](https://github.com/iller7/type-as-you-speak/issues/349)) ([4d6dbde](https://github.com/iller7/type-as-you-speak/commit/4d6dbde7edd732515d2f6ad5192c872acffebfad)), closes [#331](https://github.com/iller7/type-as-you-speak/issues/331) [#332](https://github.com/iller7/type-as-you-speak/issues/332) [#334](https://github.com/iller7/type-as-you-speak/issues/334)
* **setup:** check ydotool options and the session daemon socket ([#314](https://github.com/iller7/type-as-you-speak/issues/314)) ([b7db019](https://github.com/iller7/type-as-you-speak/commit/b7db0198fcce31df53a8d326fdb18e71dca1df52))
* **ui:** keep desktop status responsive during hardware discovery ([#353](https://github.com/iller7/type-as-you-speak/issues/353)) ([c467f98](https://github.com/iller7/type-as-you-speak/commit/c467f98d833f29207958154c5fd7fb5c69a81530)), closes [#337](https://github.com/iller7/type-as-you-speak/issues/337)
* **ui:** pause live polling when the monitor is hidden ([#358](https://github.com/iller7/type-as-you-speak/issues/358)) ([564c7de](https://github.com/iller7/type-as-you-speak/commit/564c7ded1813ea80808225f49ccd0d16349c537a))
* **whisper:** preserve short words across partial commits ([#365](https://github.com/iller7/type-as-you-speak/issues/365)) ([a993b19](https://github.com/iller7/type-as-you-speak/commit/a993b199d2d521dac099e720b6051fcbed3c4c5a)), closes [#364](https://github.com/iller7/type-as-you-speak/issues/364)


### Documentation

* align tray status wording, prebuf comment and meter guard note with the code ([#380](https://github.com/iller7/type-as-you-speak/issues/380)) ([1d04a70](https://github.com/iller7/type-as-you-speak/commit/1d04a707a9362c1cc58314d378507a2d81c6be33)), closes [#376](https://github.com/iller7/type-as-you-speak/issues/376)
* **testing:** note the pytest scratch footprint on small tmpfs /tmp ([#315](https://github.com/iller7/type-as-you-speak/issues/315)) ([e9df677](https://github.com/iller7/type-as-you-speak/commit/e9df6770f2e0bb534f04c98ebe46dd591213b1dc)), closes [#318](https://github.com/iller7/type-as-you-speak/issues/318)

## [0.10.0](https://github.com/iller7/type-as-you-speak/compare/v0.9.0...v0.10.0) (2026-12-15)


### Features

* **cli:** engine-aware download, models, and per-run engine override ([#282](https://github.com/iller7/type-as-you-speak/issues/282)) ([ea4c55c](https://github.com/iller7/type-as-you-speak/commit/ea4c55c6bc72f39b94fd0d8d6c62935b3b68e54f))
* desktop entry opens the Monitor; one-step install; one canonical icon set ([#272](https://github.com/iller7/type-as-you-speak/issues/272)) ([b9ea67f](https://github.com/iller7/type-as-you-speak/commit/b9ea67fe562dda1468a847e410724c4f69d1600e)), closes [#269](https://github.com/iller7/type-as-you-speak/issues/269) [#270](https://github.com/iller7/type-as-you-speak/issues/270) [#18](https://github.com/iller7/type-as-you-speak/issues/18)
* **engine:** engine registry, config surface and the wordless commit gate ([#277](https://github.com/iller7/type-as-you-speak/issues/277)) ([2a0609b](https://github.com/iller7/type-as-you-speak/commit/2a0609b20e86aeceefe4fa22761f7492051e2924))
* **engine:** Granite Speech engine and the [granite] extra ([#279](https://github.com/iller7/type-as-you-speak/issues/279)) ([59aa7f4](https://github.com/iller7/type-as-you-speak/commit/59aa7f48cf73d30689f114cb53bf56b417076d0c))
* **gui:** engine picker, per-engine model row, engine-aware download ([#283](https://github.com/iller7/type-as-you-speak/issues/283)) ([b629276](https://github.com/iller7/type-as-you-speak/commit/b6292761636c8d65795e44089ab0eecc1751207a))
* **gui:** reorganise the settings tabs — model, audio & desktop, typing/stability ([#287](https://github.com/iller7/type-as-you-speak/issues/287)) ([7d75de2](https://github.com/iller7/type-as-you-speak/commit/7d75de28873b185a05cd0772ea60a38b64236a41))
* **gui:** the granite journey — install-tools button, model-download visibility, size as text, engine tips ([#289](https://github.com/iller7/type-as-you-speak/issues/289)) ([911635d](https://github.com/iller7/type-as-you-speak/commit/911635d6e0d9833bc217576ac87ff54d5e8ef621))


### Bug Fixes

* **desktop:** preserve login launch and dictation lifecycle state ([#261](https://github.com/iller7/type-as-you-speak/issues/261)) ([165f815](https://github.com/iller7/type-as-you-speak/commit/165f8153e082a0f076e48bd6aee163fb0beaa372))
* **engines:** resolve lazy engine imports against the package ([#286](https://github.com/iller7/type-as-you-speak/issues/286)) ([7e7ac61](https://github.com/iller7/type-as-you-speak/commit/7e7ac615a5edb7e31539495e21ff30ebf46b9133))
* **granite:** install native package tools outside system Python ([#302](https://github.com/iller7/type-as-you-speak/issues/302)) ([6b72371](https://github.com/iller7/type-as-you-speak/commit/6b723713c49c4a4bc0bc1158fb130fc240965794)), closes [#301](https://github.com/iller7/type-as-you-speak/issues/301) [#274](https://github.com/iller7/type-as-you-speak/issues/274)
* **gui:** make the dictation-key recorder's clear button discoverable ([#273](https://github.com/iller7/type-as-you-speak/issues/273)) ([c10178a](https://github.com/iller7/type-as-you-speak/commit/c10178af98ce7e385dfc09617f4fb0b53acdce44)), closes [#271](https://github.com/iller7/type-as-you-speak/issues/271)
* **gui:** preserve corrections and custom models when editing settings ([#298](https://github.com/iller7/type-as-you-speak/issues/298)) ([430ef75](https://github.com/iller7/type-as-you-speak/commit/430ef753db1ccf121c753c2f7161a33fe2389d3d)), closes [#265](https://github.com/iller7/type-as-you-speak/issues/265) [#297](https://github.com/iller7/type-as-you-speak/issues/297)
* **gui:** restore corrections and settings after a failed save ([#300](https://github.com/iller7/type-as-you-speak/issues/300)) ([8331719](https://github.com/iller7/type-as-you-speak/commit/83317193b38b8b38f39ba35da43a8a580098dd43)), closes [#299](https://github.com/iller7/type-as-you-speak/issues/299)
* **models:** verify offline readiness and trim redundant CI jobs ([#293](https://github.com/iller7/type-as-you-speak/issues/293)) ([71d4ec1](https://github.com/iller7/type-as-you-speak/commit/71d4ec1e59614121975930ac42c7b0f868d2244f))
* **monitor:** explain Pin on top on Wayland and give Copy/Pin context help ([#268](https://github.com/iller7/type-as-you-speak/issues/268)) ([c632af2](https://github.com/iller7/type-as-you-speak/commit/c632af255d0e9b6948e825306d456f4eb9154a3e)), closes [#267](https://github.com/iller7/type-as-you-speak/issues/267)
* **session:** gate the hotword-leak guard on hotword injection ([#280](https://github.com/iller7/type-as-you-speak/issues/280)) ([3dcdf1b](https://github.com/iller7/type-as-you-speak/commit/3dcdf1b2375ae3f3aae0fa447e09118c8ac9c82a))


### Documentation

* engine-aware download journey, granite size, settings walkthrough ([#284](https://github.com/iller7/type-as-you-speak/issues/284)) ([b2972f7](https://github.com/iller7/type-as-you-speak/commit/b2972f7d46e5dd3edc2ceb4d5a1f9f115af677b6))

## [0.9.0](https://github.com/iller7/type-as-you-speak/compare/v0.8.1...v0.9.0) (2026-12-13)


### Features

* **cli:** tays gui becomes an alias that opens the Monitor on Settings ([#235](https://github.com/iller7/type-as-you-speak/issues/235)) ([6ccc244](https://github.com/iller7/type-as-you-speak/commit/6ccc24482a6a96e6850f36943d645e0aa043d50a)), closes [#232](https://github.com/iller7/type-as-you-speak/issues/232)
* **gui:** record the Dictation key in Settings and apply it on XFCE/Sway/Hyprland ([#249](https://github.com/iller7/type-as-you-speak/issues/249)) ([49f0c9f](https://github.com/iller7/type-as-you-speak/commit/49f0c9f297ded364f64db126ba540296bb07a49a)), closes [#241](https://github.com/iller7/type-as-you-speak/issues/241)
* **gui:** resizable Help panel replaces the cropped status-bar help line ([#230](https://github.com/iller7/type-as-you-speak/issues/230)) ([#236](https://github.com/iller7/type-as-you-speak/issues/236)) ([3337666](https://github.com/iller7/type-as-you-speak/commit/33376660587d236a2c5208aa499e89f2f345dcf7))
* **monitor:** flatten the nested settings tabs into one navigation level ([#229](https://github.com/iller7/type-as-you-speak/issues/229)) ([8cc14f5](https://github.com/iller7/type-as-you-speak/commit/8cc14f574f39caa7e29d287f46975656c1880796))
* **packaging:** ship the tays manual page with every install path ([#250](https://github.com/iller7/type-as-you-speak/issues/250)) ([ba3f237](https://github.com/iller7/type-as-you-speak/commit/ba3f2375154124a85cd3ed0ac600066ba5a9f52a)), closes [#248](https://github.com/iller7/type-as-you-speak/issues/248)


### Bug Fixes

* **gui:** the group titles escape their ampersands so no stray underline renders ([#247](https://github.com/iller7/type-as-you-speak/issues/247)) ([a82ba58](https://github.com/iller7/type-as-you-speak/commit/a82ba58af5020d584a2a9fb5eb3f797edcb9140f)), closes [#225](https://github.com/iller7/type-as-you-speak/issues/225)
* **gui:** the Help button and the panel's ✕ cannot take focus; F1 toggles ([#245](https://github.com/iller7/type-as-you-speak/issues/245)) ([7b01113](https://github.com/iller7/type-as-you-speak/commit/7b0111305d4e6fbfd45a9e56226c3bca73842d59)), closes [#243](https://github.com/iller7/type-as-you-speak/issues/243)
* **gui:** the listening bar keeps model and device; tails only on real drift ([#226](https://github.com/iller7/type-as-you-speak/issues/226)) ([#237](https://github.com/iller7/type-as-you-speak/issues/237)) ([abbde2c](https://github.com/iller7/type-as-you-speak/commit/abbde2cc406371aaaac473df3ce7b64019e22441))
* **monitor:** the waveform leads, the 480 px height is real, no tab scrolls sideways ([#224](https://github.com/iller7/type-as-you-speak/issues/224)) ([#242](https://github.com/iller7/type-as-you-speak/issues/242)) ([25ad1bd](https://github.com/iller7/type-as-you-speak/commit/25ad1bdf03149326c2f3ec13af9ef92bf4615654)), closes [#244](https://github.com/iller7/type-as-you-speak/issues/244)
* **privacy:** the telemetry opt-out failure escapes the GPU model ladder ([#233](https://github.com/iller7/type-as-you-speak/issues/233)) ([7d634f9](https://github.com/iller7/type-as-you-speak/commit/7d634f9685fc84c283156e4f9a21d82bfb4aab96)), closes [#231](https://github.com/iller7/type-as-you-speak/issues/231)
* **tray:** left-click starts/stops dictation and opens the monitor ([#227](https://github.com/iller7/type-as-you-speak/issues/227)) ([0279e92](https://github.com/iller7/type-as-you-speak/commit/0279e92efdfc7a36f9d14381ce696661b40f0274))

## [0.8.1](https://github.com/iller7/type-as-you-speak/compare/v0.8.0...v0.8.1) (2026-12-12)


### Bug Fixes

* replace the exact uv pin with an honest floor and track a current uv ([#219](https://github.com/iller7/type-as-you-speak/issues/219)) ([f486ee6](https://github.com/iller7/type-as-you-speak/commit/f486ee6203f1b72e35cd4875f48a981058aa6d58)), closes [#218](https://github.com/iller7/type-as-you-speak/issues/218)

## [0.8.0](https://github.com/iller7/type-as-you-speak/compare/v0.7.0...v0.8.0) (2026-12-12)


### Features

* **tray:** add the system tray icon and popup for non-KDE desktops ([#208](https://github.com/iller7/type-as-you-speak/issues/208)) ([ba83c3d](https://github.com/iller7/type-as-you-speak/commit/ba83c3dea17182c32827f34c8bbdaae4ffd3fdaf)), closes [#207](https://github.com/iller7/type-as-you-speak/issues/207)

## [0.7.0](https://github.com/iller7/type-as-you-speak/compare/v0.6.1...v0.7.0) (2026-12-12)


### Features

* **applet:** add a voice level meter, slimmer popup, and an About tab ([#201](https://github.com/iller7/type-as-you-speak/issues/201)) ([6b79514](https://github.com/iller7/type-as-you-speak/commit/6b79514026d1e70b91c6d35d6435c50454feaa4f)), closes [#107](https://github.com/iller7/type-as-you-speak/issues/107)
* **applet:** show a live transcript in the popup with edit + copy ([#202](https://github.com/iller7/type-as-you-speak/issues/202)) ([8b3109c](https://github.com/iller7/type-as-you-speak/commit/8b3109c0bc68fe51a4366f8f7fd2b2eb3e5634b5)), closes [#107](https://github.com/iller7/type-as-you-speak/issues/107)


### Bug Fixes

* **applet:** drive popup polling from PlasmoidItem.expanded ([#206](https://github.com/iller7/type-as-you-speak/issues/206)) ([f442877](https://github.com/iller7/type-as-you-speak/commit/f442877eb45a91fd137097ace4e26463bc2036ee))
* **gui:** label the corrections file rows ([#192](https://github.com/iller7/type-as-you-speak/issues/192)) ([0c186de](https://github.com/iller7/type-as-you-speak/commit/0c186de2db2d084019dc3cd5b9958834a3a2c95e)), closes [#191](https://github.com/iller7/type-as-you-speak/issues/191)
* **install:** point Python 3.15 users at the Fedora 45 RPM ([#200](https://github.com/iller7/type-as-you-speak/issues/200)) ([7120f18](https://github.com/iller7/type-as-you-speak/commit/7120f1889312cbabde9b034979fc5c2f3d0ea91a)), closes [#199](https://github.com/iller7/type-as-you-speak/issues/199) [#18](https://github.com/iller7/type-as-you-speak/issues/18)
* **models:** validate cache and manage download lifecycle ([#175](https://github.com/iller7/type-as-you-speak/issues/175)) ([1c31c5d](https://github.com/iller7/type-as-you-speak/commit/1c31c5dc8d84c1b2f5e541ec66aaf7a274c1a1f5))
* **session:** keep the last word when the speaker pauses at the end ([#169](https://github.com/iller7/type-as-you-speak/issues/169)) ([0c2d26e](https://github.com/iller7/type-as-you-speak/commit/0c2d26ec106e500357a12bb339f12c860881b0b6))
* **session:** retain bounded speech context before decoding ([#183](https://github.com/iller7/type-as-you-speak/issues/183)) ([c8f8d87](https://github.com/iller7/type-as-you-speak/commit/c8f8d8772f1cf4010f9323c995a0f3fbbc80eeee))


### Documentation

* add third-party notices workflow to developer guides ([#187](https://github.com/iller7/type-as-you-speak/issues/187)) ([e585251](https://github.com/iller7/type-as-you-speak/commit/e585251d0e51f616a9de9486d97261e387ae6cd6)), closes [#186](https://github.com/iller7/type-as-you-speak/issues/186)
* **ci:** record the pull_request_target policy for labels ([#194](https://github.com/iller7/type-as-you-speak/issues/194)) ([e567e74](https://github.com/iller7/type-as-you-speak/commit/e567e745475dc9f110e123b5f2e413e73be42c44)), closes [#193](https://github.com/iller7/type-as-you-speak/issues/193)
* complete developer guides and simplify installation ([#181](https://github.com/iller7/type-as-you-speak/issues/181)) ([aa1f739](https://github.com/iller7/type-as-you-speak/commit/aa1f739850056c0ec47bf028c8e14b44b065f9fc))
* make explicit that Refs never auto-closes issues ([#189](https://github.com/iller7/type-as-you-speak/issues/189)) ([59d4e14](https://github.com/iller7/type-as-you-speak/commit/59d4e14db28c0a0eccf783414f1a2c11a62957f2)), closes [#188](https://github.com/iller7/type-as-you-speak/issues/188)
* point first-word mis-hearings at the model size ([#197](https://github.com/iller7/type-as-you-speak/issues/197)) ([0ca3a87](https://github.com/iller7/type-as-you-speak/commit/0ca3a87875e474951c6a320818726a266248a898)), closes [#150](https://github.com/iller7/type-as-you-speak/issues/150)
* split user docs from developer docs ([#173](https://github.com/iller7/type-as-you-speak/issues/173)) ([1ddaec7](https://github.com/iller7/type-as-you-speak/commit/1ddaec7124d3440c5fa57a3b2b1f9873d648be9a))
* unify the light and dark colour schemes ([#196](https://github.com/iller7/type-as-you-speak/issues/196)) ([f218c50](https://github.com/iller7/type-as-you-speak/commit/f218c50a699df5ab1387c9f3a2d1888adc324dac)), closes [#195](https://github.com/iller7/type-as-you-speak/issues/195)

## [0.6.1](https://github.com/iller7/type-as-you-speak/compare/v0.6.0...v0.6.1) (2026-12-01)


### Bug Fixes

* bind release publication to the verified tag commit ([#138](https://github.com/iller7/type-as-you-speak/issues/138)) ([1469079](https://github.com/iller7/type-as-you-speak/commit/146907972e1fdc42db4c2e5c66e87bbd4a8e7ced))
* gate append-only commits on re-decode survival (no churn blends) ([#127](https://github.com/iller7/type-as-you-speak/issues/127)) ([7989b5a](https://github.com/iller7/type-as-you-speak/commit/7989b5a77902d3d3f462b9c43f68a87c230288f0))
* **installer:** stage locked source installs with recovery and rollback ([#163](https://github.com/iller7/type-as-you-speak/issues/163)) ([4d1f51d](https://github.com/iller7/type-as-you-speak/commit/4d1f51d537c83e5f89d8568591b9167cd63b347c))
* **lifecycle:** keep the session lock valid during handover ([#141](https://github.com/iller7/type-as-you-speak/issues/141)) ([9217679](https://github.com/iller7/type-as-you-speak/commit/921767967b323748f5374194a02d8213d317048d)), closes [#136](https://github.com/iller7/type-as-you-speak/issues/136)
* **platform:** preserve bundled input-tool PATH priority ([#142](https://github.com/iller7/type-as-you-speak/issues/142)) ([e95f375](https://github.com/iller7/type-as-you-speak/commit/e95f375522e17d7d2b4cbd41f80b16373e01a999)), closes [#137](https://github.com/iller7/type-as-you-speak/issues/137)
* **privacy:** keep dictated text out of input-helper arguments ([#140](https://github.com/iller7/type-as-you-speak/issues/140)) ([6c456ef](https://github.com/iller7/type-as-you-speak/commit/6c456ef516ca6b2e8613f6c0561911de1675ded5)), closes [#135](https://github.com/iller7/type-as-you-speak/issues/135)
* **release:** update root uv lock version through structured TOML ([#164](https://github.com/iller7/type-as-you-speak/issues/164)) ([5691b65](https://github.com/iller7/type-as-you-speak/commit/5691b65a93a2ab4f86e79866919f28934f76b867)), closes [#134](https://github.com/iller7/type-as-you-speak/issues/134)
* **release:** validate candidate package inventory and metadata ([#144](https://github.com/iller7/type-as-you-speak/issues/144)) ([af8f5e8](https://github.com/iller7/type-as-you-speak/commit/af8f5e8a974ded71bf73329110040a0f679a47c2))
* **release:** verify uploaded assets before sealing the draft ([#143](https://github.com/iller7/type-as-you-speak/issues/143)) ([438b0d0](https://github.com/iller7/type-as-you-speak/commit/438b0d0176e712b56f543dd7f5611855b2f031bf))
* **session:** keep the in-progress first word on short-speech rounds ([#124](https://github.com/iller7/type-as-you-speak/issues/124)) ([#149](https://github.com/iller7/type-as-you-speak/issues/149)) ([5bc827d](https://github.com/iller7/type-as-you-speak/commit/5bc827d38b13805efab2d27e37694d1c0f4fbde7))
* **session:** keep the soft onset of the first word in the head-trim ([#148](https://github.com/iller7/type-as-you-speak/issues/148)) ([7f0fc7a](https://github.com/iller7/type-as-you-speak/commit/7f0fc7ae77fa144fe23221def621f2fc89032854)), closes [#124](https://github.com/iller7/type-as-you-speak/issues/124)


### Documentation

* **site:** branded headers, sidebar icon, footer project links, docs-serve ([#152](https://github.com/iller7/type-as-you-speak/issues/152)) ([2069524](https://github.com/iller7/type-as-you-speak/commit/20695248bd9afaca21e43cbde37fc8976f61ebfc))
* **site:** refresh environment guidance and site styling ([#159](https://github.com/iller7/type-as-you-speak/issues/159)) ([c126595](https://github.com/iller7/type-as-you-speak/commit/c12659575ebdfd402f6b7fdaad30c243fddce772))
* **site:** refresh the landing page and automate Pages builds ([#146](https://github.com/iller7/type-as-you-speak/issues/146)) ([804da0e](https://github.com/iller7/type-as-you-speak/commit/804da0ecbdd524372d60a616aae2fa712122b6f9))

## [0.6.0](https://github.com/iller7/type-as-you-speak/compare/v0.5.7...v0.6.0) (2026-11-29)


### Features

* auto-stop the session after a silence timeout (default 20s) ([#108](https://github.com/iller7/type-as-you-speak/issues/108)) ([f9f6562](https://github.com/iller7/type-as-you-speak/commit/f9f6562e6f7cc656fea29ee02d7d4a6c894baf4f))
* log decoded text per decode path for the stray-word investigation ([#118](https://github.com/iller7/type-as-you-speak/issues/118)) ([#119](https://github.com/iller7/type-as-you-speak/issues/119)) ([8a49d5e](https://github.com/iller7/type-as-you-speak/commit/8a49d5ea60e39e9b006cea31da76042043ee3d46))
* provisional live dictation text — show and correct while speaking ([#114](https://github.com/iller7/type-as-you-speak/issues/114)) ([bc6fa2c](https://github.com/iller7/type-as-you-speak/commit/bc6fa2c43b1a71ec592474501638bbd6daccacf4))


### Bug Fixes

* enforce single-instance for sessions and the settings window ([#121](https://github.com/iller7/type-as-you-speak/issues/121)) ([9048130](https://github.com/iller7/type-as-you-speak/commit/9048130485b0bff581b9b62f40949211eeb637fb))
* keep the sentence onset in a pre-roll ring instead of discarding it ([#116](https://github.com/iller7/type-as-you-speak/issues/116)) ([#123](https://github.com/iller7/type-as-you-speak/issues/123)) ([e34ce45](https://github.com/iller7/type-as-you-speak/commit/e34ce45bb4a24104c40ad70d8ced674faa9ad9a4))
* stop the detected GPU name from stretching the settings window ([#112](https://github.com/iller7/type-as-you-speak/issues/112)) ([7e6162d](https://github.com/iller7/type-as-you-speak/commit/7e6162d6918e1aae2499ba51149baefaba7387a1)), closes [#111](https://github.com/iller7/type-as-you-speak/issues/111)


### Documentation

* warn that a strong hotword bias can insert the word at sentence ends ([#125](https://github.com/iller7/type-as-you-speak/issues/125)) ([1625c80](https://github.com/iller7/type-as-you-speak/commit/1625c80c73cb8d99e86ffebcfd55e4510648e26b))

## [0.5.7](https://github.com/iller7/type-as-you-speak/compare/v0.5.6...v0.5.7) (2026-11-29)


### Bug Fixes

* persist correction lists before the config references them ([#103](https://github.com/iller7/type-as-you-speak/issues/103)) ([1b8cbd6](https://github.com/iller7/type-as-you-speak/commit/1b8cbd64fae428b99849725e8ab34b1131cbc9d1)), closes [#4](https://github.com/iller7/type-as-you-speak/issues/4)


### Documentation

* correct the release-as escape-hatch guidance ([#94](https://github.com/iller7/type-as-you-speak/issues/94)) ([3f54581](https://github.com/iller7/type-as-you-speak/commit/3f5458186cfbb9592e669e721442af2b01bec20f))
* remove the remaining TODO.md references ([#102](https://github.com/iller7/type-as-you-speak/issues/102)) ([f7f6853](https://github.com/iller7/type-as-you-speak/commit/f7f6853fb1574496709d353ac3a386de11b5a320))
* retire TODO.md; GitHub Issues is the tracker ([#101](https://github.com/iller7/type-as-you-speak/issues/101)) ([b89b684](https://github.com/iller7/type-as-you-speak/commit/b89b68425cedc1126049f6bd2835e6efd37a6993))

## [0.5.6](https://github.com/iller7/type-as-you-speak/compare/v0.5.5...v0.5.6) (2026-11-28)


### Documentation

* state the branch-naming convention and refresh the release flow ([#88](https://github.com/iller7/type-as-you-speak/issues/88)) ([455e0af](https://github.com/iller7/type-as-you-speak/commit/455e0afa5d90283bd71139cbf81601f7ee04694c))

## [0.5.5](https://github.com/iller7/type-as-you-speak/compare/v0.5.4...v0.5.5) (2026-11-28)


### Bug Fixes

* cap append-only log growth with bounded retention ([#85](https://github.com/iller7/type-as-you-speak/issues/85)) ([bef5a2e](https://github.com/iller7/type-as-you-speak/commit/bef5a2eba61bc013523929c3c8b4b2b45c7c150e))

## [0.5.4](https://github.com/iller7/type-as-you-speak/compare/v0.5.3...v0.5.4) (2026-11-28)


### Bug Fixes

* keep diagnostic metadata private ([#67](https://github.com/iller7/type-as-you-speak/issues/67)) ([81e398d](https://github.com/iller7/type-as-you-speak/commit/81e398d6651b233cafa3978d1afcad5a0fe33931))
* report dictation readiness accurately ([#65](https://github.com/iller7/type-as-you-speak/issues/65)) ([c54c564](https://github.com/iller7/type-as-you-speak/commit/c54c564dd706728f76534ccd0456293478a6f4fb))
* resume verified draft release uploads ([#69](https://github.com/iller7/type-as-you-speak/issues/69)) ([8789c6a](https://github.com/iller7/type-as-you-speak/commit/8789c6a07363be60a5598fb7de2060b74fdee60a))


### Documentation

* explain CI validation scope ([#63](https://github.com/iller7/type-as-you-speak/issues/63)) ([408be0d](https://github.com/iller7/type-as-you-speak/commit/408be0d06355bd95b515459c4c3688b677736547))

## 0.5.2 – 0.5.3 (2026-11-24)

Recorded before release-please automation; v0.5.2 was withdrawn and replaced by v0.5.3.

### Security

- Fail closed on dependency advisories and scanner failures; audit the versions bundled in native packages.
- Remove dictated text from normal and dry-run logs, restrict session state/log permissions, and replace broad input-group setup advice.

### Build and maintenance

- Refresh runtime/tool dependencies, commit a universal uv lockfile, and use Python 3.14 for development while testing 3.11–3.14.
- Add shared code checks, Linux package build/install matrices, portable macOS/Windows checks, release metadata validation, checksums and provenance.
- Include downstream build inputs in source archives, bind Debian packages to their Python ABI, use offline RPM inputs, and fix Arch build commands.
- Add pinned developer tools, ownership, contribution/security policies, issue forms and weekly dependency updates. Reduce Qt to Essentials.
- Pin experimental Flatpak sources and add an offline dependency generator; keep it out of published release assets pending desktop/sandbox validation.

### Added

- **Settings GUI — `tays gui`** (optional `gui` extra: PySide6 + tomlkit): a window to pick models and options instead of editing TOML — General tab (Model & device, Background audio), Corrections tab (hotwords + hallucination tails, each inline and file-backed), and Advanced tab (Typing & pacing, Decode stability). Model picker marks each model _downloaded_ / _not downloaded_ with an on-demand **Download** button; device is a radio choice (Auto / GPU-CUDA / GPU-ROCm(AMD) / CPU — vendor options greyed out with a reason when absent); language is a dropdown of flags + native names; hovering any field shows what it does. Saving preserves the config file's comments.
- **`status --json` / `stop --json` / `toggle --json`:** machine-readable state (running, pid, model, device, **and the exact runtime GPU**) — the contract desktop applets drive the app through.
- **Audio ducking instead of hard-mute:** while the mic is live the default sink is lowered to `duck_volume_pct` (default 5%) with a graceful fade (`duck_ramp_ms`, default 400 ms) and ramped back up on stop — background music keeps playing quietly. `duck_volume_pct = 0` restores the old hard-mute. A hard-killed session's duck state is restored on the next start.
- **`hotwords` + `hotwords_file` config keys:** bias the decoder toward words Whisper otherwise mishears (proper nouns, names, jargon). `hotwords` is an inline comma-separated list; `hotwords_file` points at a plain text file (one entry per line, `#` comments allowed) — a shareable list for a team or topic. Both combine, deduped case-insensitively. A starter list ships at `config/hotwords.example.txt` and `tays setup` drops a copy next to your config. (`DICTATE_HOTWORDS` / `DICTATE_HOTWORDS_FILE` overrides.)
- **CPU fallback model `small.en`:** when the GPU decode is unstable, the session continues on CPU `small.en` int8 (was `base.en`).
- **KDE Plasma panel applet** (`org.iller7.tays`): an always-present mic icon in the panel — **grey** while stopped, **red** while a dictation session is live. Left-click pops up the compact status (model + where it runs — GPU name, or the CPU name on CPU) with Start/Stop and Settings (failures are shown in the popup instead of doing nothing); right-click is deliberately short: Start/Stop (flips with the live state) + Settings (→ `tays gui --detach`). Runs entirely inside `plasmashell` — no extra process, no daemon — driving `tays status --json` / `tays toggle` as short-lived commands and finding `tays` in the usual install locations. Shipped at `applet/` in the repo; `./install.sh --applet` installs it plus the mic icons into the icon theme (where Plasma looks for applet icons), writing a standard `index.theme` if the hicolor theme is missing one and refreshing the icon cache.
- **CPU name in the status:** `tays status --json` now includes the CPU model name (`"cpu": "AMD Ryzen 7 9700X …"`, from `/proc/cpuinfo`, `lscpu` fallback) — the settings status line and the panel applet show it when the session runs on the CPU, mirroring the GPU name on GPU.
- **`tays gui --detach`:** launches the settings window in its own session and returns immediately — used by the panel applet so it is never blocked for the lifetime of the window.
- **`hallucination_tails_file`:** a file of extra tail phrases (one per line, `#` comments allowed), combined with the inline `hallucination_tails` list and deduped — the shareable-list treatment of `hotwords_file`, mirrored for tails (`DICTATE_TAILS_FILE` override).
- **Corrections tab in the settings GUI (redesigned):** hotwords and hallucination tails each get **one editor** showing the list that's actually in effect (inline + file combined, one per line) and **one file entry** — pre-filled with the natural home next to your settings (e.g. `~/.config/type-as-you-speak/hotwords.txt`), so there is always a visible, sensible path and an existing hotwords file is picked up and wired in on Save. Save writes the list to exactly one place — the file when a path is set (the inline copy is cleared so the list isn't duplicated), or the settings when no path is set.
- **Model as a notched slider in the settings GUI:** the model dropdown is now a slider with one notch per standard model, smallest → largest (tiny → base → small → medium → large-v3-turbo → large-v3), with **the language row first** above it. The language decides the meaning of the notch: English/Auto means the English-only `.en` model; any other language automatically means the multilingual model of the same size — so "dictating French into a `.en` model" (the top cause of degraded recognition) can no longer happen silently. Each notch shows _downloaded_ / _not downloaded_; the **Download** button fetches the model at the current notch. A model set in the config that isn't on the slider is shown as-is, with a note.
- **Settings GUI status-line sync:** while a session is running on one device and the config selects another, the status line appends "(configured: … — applies to the next session)" — the panel and the radio buttons can no longer look out of sync.

### Changed

- **Settings GUI device radios gated on the installed CTranslate2 build:** a vendor option (CUDA / ROCm) is enabled only when the installed build can actually use that GPU — hardware presence alone no longer enables it. (An AMD iGPU with the CUDA build now greys out ROCm and explains why in the tooltip.)
- **Settings GUI i18n-ready:** all window strings route through `QObject.tr()` (and the applet uses QML `i18n()`), ready for `.ts`/`.qm` translations.
- **Settings GUI help text rewritten in plain English:** every hover explanation now starts with what the option does in everyday language ("How quiet the music and other sound get while you're talking…"), with the technical detail after — no degree required.
- **Plain-English labels in the settings GUI:** the "duck level" row is now "Reduce background volume to (% — 0 = mute)" (the word _ducking_ lives in the hover help, where the technical belongs).
- **Settings window sized to its content:** with the compact tabs the fixed 780 px height left an empty band at the bottom — the window now sizes to the tabs (`adjustSize`).
- **Saving a list file keeps its header comments:** a GUI Save of the hotwords/tails editor no longer strips the "# one entry per line…" explanation that makes the file self-documenting.
- **Applet made compact:** the left-click popup is smaller (slim buttons, tighter margins) and the right-click menu is just Start/Stop + Settings.

### Fixed

- **Dictation duplicated everything (two sessions at once):** `tays start` had no single-instance guard — a second `start` while a session ran launched a second engine and overwrote the pidfile (the first became an unstoppable zombie); both listened on the same mic and both typed into the same window, so every phrase landed 2–3×. `start` now refuses when a session is already running ("already running (pid N) — use 'tays stop' first") and the engine logs its own pid so log lines are attributable. (`toggle` was already safe.)
- **Applet blank icon + empty popup:** the QML called `Qt.env("HOME")`, which does not exist in QML — the resulting TypeError killed the icon binding and the popup at once. Command paths now use `$HOME` shell expansion (the `executable` data source runs commands through a shell), verified under plasmashell's own environment. Follow-ups from the first re-add: the **icon was still blank** because applet icons resolve through the icon theme (no system applet ships `contents/icons`) — the mic icons are now installed into the `hicolor` theme by `./install.sh --applet`; and **Settings did nothing** because (a) the running `plasmashell` kept the first-compiled version of the applet in memory for the life of the session (the applet now ships under a fresh package id, `org.iller7.tays`, which loads cleanly; if a session ever holds stale code, a desktop logout clears it) and (b) the settings window ran in the foreground, holding the applet's "busy" flag — it now launches with `tays gui --detach`.
- **Applet buttons dead + menu stuck on "Start dictation" while a session ran:** the Plasma `executable` data source does not re-run a source string it has already connected — so after the first command, both the 2-second status polls and repeat Start/Stop clicks silently no-opped, leaving the menu on "Start" and `busy` held forever. Every run now gets a UNIQUE source (a trailing shell comment — `tays toggle #42` still runs `tays toggle`, verified through the engine's own `sh -c` path); a 20-second watchdog clears `busy` if a command never reports; failures show the CLI's stderr line in the popup instead of a silent no-op; and state changes / failures are `console.log`/`console.warn`'d so `journalctl _PID=<plasmashell>` carries the evidence.
- **Applet QML binding error (`Unable to assign double to int` at main.qml:283 in the journal):** `font.pixelSize: Kirigami.Units.fontPixelSize - 1` is a JS double; wrapped in `Math.floor(…)`.
- **Applet icon not resolving on a fresh hicolor theme:** the user-level hicolor theme can ship without an `index.theme` (as on a stock install), which icon lookups ignore. `./install.sh --applet` now writes a standard `index.theme` (listing every directory already present) when one is missing, and refreshes the icon cache when `gtk-update-icon-cache` exists.
- **GUI model download result clobbered:** the status timer re-consumed the finished download every tick, so the true outcome (e.g. a successful "Downloaded ✓") was overwritten by "unknown error" a second later. The result is now consumed exactly once; the final message stays. Related: `large-v3-turbo` was always shown "not downloaded" (its Hugging Face repo is `mobiuslabsgmbh/…`, not `Systran/…`) — availability now resolves the repo via faster-whisper's own mapping, and downloads log to `~/.local/state/type-as-you-speak/model-download.log`.
- **Degenerate decodes under GPU contention** (observed with Ollama serving on the same GPU): repetition loops (`Cl- Cl- Cl-`), re-emitted phrases (the same sentence typed 3–4×), and mishears. Suppressed at the decode level (`no_repeat_ngram_size=2`, `condition_on_previous_text=false` — both configurable, `0`/`true` restores old behaviour) and at the commit level (runs of the same word 2+ are stripped).
- **Stray trailing hallucinations over silence** (`All right.` on 0.14 s, `you` on 0.08 s, `ships.` on 0.18 s, `Hi.` after a long pause): a trailing run stamped faster than ~0.1 s per word is dropped, and a trailing word whose audio span has no VAD speech energy is dropped (max two, real words untouched).
- **Hotword prompt leaks:** whisper can re-emit the hotword prompt itself as "transcription" (observed: `for the Linux, glue, productised, per-disk, for all the` stamped over 0.06 s). A segment naming 3+ distinct hotwords is now dropped as a leak and logged; the real words around it survive.
- **Tail recovery re-decoding your silence:** the leftover-audio recovery path now checks the VAD first (its own comment always claimed it did) — a silent tail is consumed instead of being re-decoded into a hallucinated closing word. Recovered words pass the same trailing guard as the main path, and genuine recoveries (real speech the model stopped before) still work.
- **False CPU-fallback trigger:** the repetition-loop tripwire now requires 3+ back-to-back (a Whisper segmentation stutter on a legit word like `end end` no longer locks the session to CPU).

## [0.5.1] - 2026-11-23

### Changed

- **New app icon:** a clean, simplified vector design (smooth edges, no bitmap noise) in a soft pastel palette — periwinkle outline and stand, mint top, coral body, and a soft-rose accent band. Shipped as a hand-authored SVG master plus all five rendered PNG sizes (512/256/128/64/32), so the icon in every package is crisp and metadata-free.

### Added

- **Automated release pipeline:** a GitHub Actions `release` workflow that, on a `v*` tag, checks the tag matches the project version, builds the sdist, wheel, and a `.deb`, and publishes them as a GitHub release with the CHANGELOG slice as the notes.
- **`RELEASES.md`:** the step-by-step checklist for cutting a release through the new pipeline (tag → CI → artifacts → AUR hash update).

## [0.5.0] - 2026-11-22

### Added

- **App identity:** an icon (transparent background, no embedded metadata), a `.desktop` file, and AppStream `.metainfo.xml` in `data/` — so the app shows up cleanly in app stores (KDE Discover / KDE Marketplace via Flathub, GNOME Software, …).
- **Packaging scaffolds for the distribution channels**, all CPU builds, under `packaging/`: a Flatpak/Flathub manifest, an AUR `PKGBUILD`, a `.deb` builder (`build-deb.sh`), and a Fedora/Copr `spec`.
- `tays` now **auto-starts the `ydotoold` daemon** if it isn't running (needed inside the Flatpak sandbox, and handy on any host without a user service).

## [0.4.0] - 2026-11-22

### Added

- **`tays models`** — lists the Whisper models with their download sizes and a one-line note each, and marks your current choice.
- **`tays start --model NAME`** (and `tays toggle --model NAME`) — pick a model for a single run without editing config (sets `DICTATE_MODEL`).

### Changed

- **Default model is now `small.en`** (~484 MB) — a lighter, faster first-run that still sounds good. Bump to `medium.en` or `large-v3-turbo` for more accuracy. (Set your own in `~/.config/type-as-you-speak/config.toml`.)

## [0.3.0] - 2026-11-22

### Added

- **`tays keybind`** helper: prints the exact, copy-paste steps to bind a Dictation key for your desktop — auto-detects KDE / GNOME / Sway / Hyprland / XFCE, or `--de <name>` to target one. It recommends the env-safe wrapper already on your PATH and notes the binding is a _run-command_ (so it never types into your window). `tays setup` now points here too.

## [0.2.0] - 2026-11-22

### Added

- **X11 support.** Keystroke injection via `ydotool` already works on both Wayland and X11; the clipboard-fallback tool is now chosen per session (`wl-copy` on Wayland, `xclip` on X11). `install.sh`, `tays setup`, and the docs no longer treat X11 as unsupported — a GUI session (Wayland _or_ X11) is all that's required. On X11, install `xclip` for the clipboard fallback.

## [0.1.1] - 2026-11-22

### Fixed

- **Hallucination filter now strips Whisper's stock "closing" phrases wherever they appear in a commit — not only at the tail.** A spliced-in phrase such as `… what would it take? Thank you for watching. Please` is now cleaned even when real words follow it (Whisper inserts these mid-stream, not just at the end). `clean_hallucinations` was also lifted to a module-level, testable function.

## [0.1.0] - 2026-11-22

### Added

- First public release: Mac-like, **type-as-you-speak dictation for Linux (Wayland)** — the words you say are typed into the focused window as you talk.
- `tays` CLI: `start` / `stop` / `toggle` / `status` / `setup`.
- Config-driven: `config/default.toml`, a user file at `~/.config/type-as-you-speak/config.toml`, and `DICTATE_*` env overrides.
- GPU auto-detect (`auto` | `cuda` | `cpu`) using the CTranslate2 CUDA build, with a CPU fallback.
- `install.sh`: idempotent, no `sudo`, and an **editable install** so the repo stays the single source of truth (`git pull` updates the tool with no reinstall).
- Silero VAD, streaming commit with sentence-context finalisation, prompt-echo stripping, trailing-hallucination filter, output muting while live, and a `DICTATE_DRY_RUN` test mode.
