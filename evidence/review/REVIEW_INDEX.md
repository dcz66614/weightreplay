# P054 WeightReplay — Review Index

- Source tree at commit `7dfa4480058711424483fa0c5a88d01d7325aa45`. `release/` is excluded: this index lists exactly the files inside `release/source-release.zip`. `release/RELEASE_MANIFEST.json` carries the authoritative per-file hashes for the frozen tree (this index's own hash is recorded there).
- First-party files listed: 124. Review packs: 6 (`evidence/review/REVIEW_PACK_01.md` .. `REVIEW_PACK_06.md`), covering pyproject/MANIFEST.in/requirements.in, all of `src/weightreplay/`, `app.py`, `tests/` (including the independent oracle), `scripts/`, and `.streamlit/config.toml`, batched at ~60 KB.
- Test evidence: `evidence/review/RE_REVIEW_R1.md`, `evidence/review/T014R_REPRODUCERS.md`, `evidence/tests/`, `evidence/performance/T013_PERFORMANCE.md`, `evidence/package/`.
- "Read" column: YES = reproduced in a review pack for the final reviewer; INDEX = listed here with hash (fixtures/docs/logs are verified by the gate log and manifest rather than reproduced).

| Path | Bytes | SHA-256 | Purpose | Read |
|---|---:|---|---|---|
| `.gitignore` | 60 | `efe53c65650fc095ea32a4b6b5c7ac56afe855bf8aa145f55076babcfa919ed9` | Git ignore rules | INDEX |
| `.streamlit/config.toml` | 112 | `4b91bcd8f9b68d5e91b8da11954981901203d9f6259b9ae384505470cfd208b3` | Loopback UI server configuration | YES (pack) |
| `CHANGELOG.md` | 4134 | `874b1ffca86ac6eb5f91c14d52865450ae41469617bf54335476ef05b07ac2d1` | Version history | INDEX |
| `LICENSE` | 1082 | `f7f169aa95b3f5ff225244f5d5dc21d7f5b41c4bdd61e49988b7ffb4b38ca3ff` | MIT license | INDEX |
| `MANIFEST.in` | 413 | `781919da4977d277fadff2e753096641ed99f837268829ec3e8fc2de8dfe9833` | sdist file inclusion rules | YES (pack) |
| `README.md` | 11952 | `4da258d3e76a18d12483ae4ff1997a48a456e5f0343080c97b56d812f6ad76ff` | User documentation, quickstart, known limitations | INDEX |
| `THIRD_PARTY_NOTICES.md` | 2071 | `2807edbc7360e9e49589b4e5949586dd500846a26eac1f12fa8df1b629f7b80f` | Third-party dependency notices | INDEX |
| `app.py` | 4014 | `116cd703721b741334b4a0b050c9f09d099d7203cb1666e0087a90f41a459077` | Streamlit UI entry point | YES (pack) |
| `docs/RUNBOOK.md` | 6418 | `4d6a389522bb5c509682301802f06a1921b4d7bfd48ed11d381073fa7500e728` | Operator documentation | INDEX |
| `evidence/environment/T001_ENV.md` | 2378 | `1cb9b80446d25fa93a52cb58a346c0997e91d7a504f67ae3594abc78635cc906` | Environment probe record | INDEX |
| `evidence/package/SHA256SUMS.txt` | 194 | `2663748e0085702f1d18d2ec42722d7b0eeb9d6730f1b8f15b05e86c5629aa5c` | Packaging build/install evidence | INDEX |
| `evidence/package/build.log` | 18793 | `60b91207d6bc53b6fa0d41b10dae5031805e4d2bb74f7c43f3ec8de28059666a` | Packaging build/install evidence | INDEX |
| `evidence/package/install-smoke-rc3.log` | 3060 | `f8052dd4e4169b27d0afb63c366fdbddc03a2bac8a6218f970398d21256061e7` | Packaging build/install evidence | INDEX |
| `evidence/package/install-smoke.log` | 6800 | `aa94690298dad8426d4c1fba4c2071f13467eafa51901ee5393976e956dfed63` | Packaging build/install evidence | INDEX |
| `evidence/performance/T013_PERFORMANCE.md` | 2555 | `46f335abb645d5af01cd6eee7e4bd8a07cebf378219f230221a9c5ba870dca64` | Performance gate evidence | INDEX |
| `evidence/review/FINAL_REVIEW_R1.md` | 4463 | `94bf948c374240e0c28e5d00ec58ca345d8ec35b2b97078811797230ceb55929` | Independent review evidence | INDEX |
| `evidence/review/FINAL_REVIEW_R2.md` | 4663 | `a64aa7b99cbea33773c77075b12431243b5a00c053c53f9a5ee6b910b34138f9` | Independent review evidence | INDEX |
| `evidence/review/INDEPENDENT_REVIEW.md` | 16503 | `e0288f7a2773d1b6c24318ed9e4d1eb32e8bef4b8b514354294402f048f86742` | Independent review evidence | INDEX |
| `evidence/review/REVIEW_INDEX.md` | — | `self (hash in release manifest)` | Final-review index (this file) | INDEX |
| `evidence/review/REVIEW_PACK_01.md` | 54670 | `b219bf2a9d04739a9c8dac9bcd7c428cb210186a16ec91c0524c3371e761c3f8` | Final-review source pack (this evidence set) | INDEX |
| `evidence/review/REVIEW_PACK_02.md` | 51343 | `35013d61cb88b85025bd518e5752a953e2b900c72f4234ce25752914b0166a27` | Final-review source pack (this evidence set) | INDEX |
| `evidence/review/REVIEW_PACK_03.md` | 55214 | `33e4a4c33c8c6d202aa5bb654133bfe2145f59b1a30b91bab062b03d498689c8` | Final-review source pack (this evidence set) | INDEX |
| `evidence/review/REVIEW_PACK_04.md` | 56195 | `50052c16620e395ab3ddccfef003df1b3d4a51de3463c8cd64f9665a5b0b9335` | Final-review source pack (this evidence set) | INDEX |
| `evidence/review/REVIEW_PACK_05.md` | 58201 | `08f6faa4f7a0463a20af5486eae1d0f949c6b5051587ed032eabadceff91da79` | Final-review source pack (this evidence set) | INDEX |
| `evidence/review/REVIEW_PACK_06.md` | 40137 | `15d5e2b921354466c41da7c24001fa60189e47ff7baee9e3fded3abe138790d7` | Final-review source pack (this evidence set) | INDEX |
| `evidence/review/RE_REVIEW_R1.md` | 7071 | `88f52820a66bf999cafc783e348e13a99187f3610b6d3aebe32499200d356fa3` | Independent review evidence | INDEX |
| `evidence/review/T014R_REPRODUCERS.md` | 2038 | `711847682a2ae9ba01ab0fba1eefd4c28db8f83825473abbb6f67b522b6af86e` | Independent review evidence | INDEX |
| `evidence/review/TEST_RESULTS.md` | 7441 | `07f23ed7ff81fca543da6142f352f82cdb571dfeaf088a8f50f8d8e46342f96c` | Independent review evidence | INDEX |
| `evidence/review/r1_reproducers.py` | 2942 | `4e0d4c4b9a393260e6abcf24cc0579d4f47abc40769679595c2b5d6b2190b202` | Independent review evidence | INDEX |
| `evidence/review/r2_reproducers.py` | 4784 | `8df743d310d0c20b84ae59892a299aea466c651e622e219b2ba38bd7b9343829` | Independent review evidence | INDEX |
| `evidence/review/t014r_reproducers.py` | 12080 | `3ec52d769ce7432e3987a8371dd6f3f4ccb5d763c945eb35acdcb0c7b31bfec9` | Independent review evidence | INDEX |
| `evidence/screenshots/README.md` | 1127 | `295da68f43db1114e41d559fac3c9a6685f97ecaa001453d2fddba12ba387e2d` | Offline UI evidence substitute (live browser NOT_TESTED) | INDEX |
| `evidence/screenshots/WR-B-drift/drifted.html` | 4856121 | `5247e3b6620c9d672cd17ef16516b028550b7e2a13f9fc085972917479e0c58b` | Offline UI evidence substitute (live browser NOT_TESTED) | INDEX |
| `evidence/screenshots/WR-B-drift/equity-normalized.html` | 4856600 | `91be6af37ca2e4754c91f2259c437650fe0dd7817d71a346184daebfef2acbd0` | Offline UI evidence substitute (live browser NOT_TESTED) | INDEX |
| `evidence/screenshots/WR-B-drift/equity.html` | 4856563 | `8848caf8286bbf7bf098012d4f076426056571b6fd25fd2f0bf06678f548f808` | Offline UI evidence substitute (live browser NOT_TESTED) | INDEX |
| `evidence/screenshots/WR-B-drift/executed.html` | 4857022 | `97f8dc957b2759de1c71fe35c2acaf567770e5b7101caecdea3d422e0bd45ef3` | Offline UI evidence substitute (live browser NOT_TESTED) | INDEX |
| `evidence/screenshots/WR-B-drift/report.html` | 7528 | `f270506347956985ff7ed488741fc3849566d346fb79a2701aad2b6f28d4403f` | Offline UI evidence substitute (live browser NOT_TESTED) | INDEX |
| `evidence/screenshots/WR-B-drift/target.html` | 4855964 | `2adb78b58a0133917324aaf04a28abab98b2364831b248512da5d38b0d508d6c` | Offline UI evidence substitute (live browser NOT_TESTED) | INDEX |
| `evidence/screenshots/WR-B-drift/turnover-cost.html` | 4856452 | `41182485805e71d5877eecda322021658836a515d7979e954d95aa81fc86ca73` | Offline UI evidence substitute (live browser NOT_TESTED) | INDEX |
| `evidence/screenshots/WR-D-cash-constraint/drifted.html` | 4856001 | `17ca4c6ec2fc5400841592fd53e5533b5e2abec21ab866b84ce7738aab7de3ef` | Offline UI evidence substitute (live browser NOT_TESTED) | INDEX |
| `evidence/screenshots/WR-D-cash-constraint/equity-normalized.html` | 4856592 | `076df6a4ac49d8229a55c1b97796de3e0532e95d62f9a8073be3d11ef509c080` | Offline UI evidence substitute (live browser NOT_TESTED) | INDEX |
| `evidence/screenshots/WR-D-cash-constraint/equity.html` | 4856539 | `5a6a638c66f8c3a75a385c997cb389046dcd02e8432aa862e50bc28c327782a5` | Offline UI evidence substitute (live browser NOT_TESTED) | INDEX |
| `evidence/screenshots/WR-D-cash-constraint/executed.html` | 4856661 | `7a102f5554f893ae426d865d220812ccc3ccb67597cc3e32e4580b06c7597be6` | Offline UI evidence substitute (live browser NOT_TESTED) | INDEX |
| `evidence/screenshots/WR-D-cash-constraint/report.html` | 11146 | `50eda3dccfb82ef3fe322562100bd51cfd6c07624358d2ac48d9e811073f2149` | Offline UI evidence substitute (live browser NOT_TESTED) | INDEX |
| `evidence/screenshots/WR-D-cash-constraint/target.html` | 4855892 | `1a90bb4badcb6d2ff2ab42d17027580837cc383f2df084677cdcfedd51730218` | Offline UI evidence substitute (live browser NOT_TESTED) | INDEX |
| `evidence/screenshots/WR-D-cash-constraint/turnover-cost.html` | 4856849 | `b8a0067c56e8604d17644010982a89bd5aba71d1def9029e0c044e7a854302d7` | Offline UI evidence substitute (live browser NOT_TESTED) | INDEX |
| `evidence/test-logs/T016.log` | 3681 | `018826f9a9e79e53567833b080b33a1e6b57922c7a6776b2977353322f58aa01` | Project evidence | INDEX |
| `evidence/test-logs/T017.log` | 4453 | `b8007d94db56cb6b1b0c52ef30c8f0b93f29ce44a03573deacaa9559b66b7839` | Project evidence | INDEX |
| `evidence/test-logs/T018.log` | 4917 | `55e186b105714360235d25e5f4b54e6db3d4c9ebc45d325951d912ed75089b91` | Project evidence | INDEX |
| `evidence/tests/T006_ORACLE.log` | 4171 | `7bf5ccc784b7545d0e4efa225068e00a07a59f08332c53194e3c3d46ed23a3a6` | Test evidence logs | INDEX |
| `evidence/tests/T012_E2E.log` | 2132 | `586412e3a0fb4b67654dfabe18fcadeef768f200acbf84f55f285d0151db94d2` | Test evidence logs | INDEX |
| `evidence/ui/T009_STARTUP.log` | 279 | `3af359d33e75551f94d146680f803b45c5ed9cd4b856ea47b54ba3cba6ab60e3` | UI startup evidence | INDEX |
| `fixtures/.gitkeep` | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | Synthetic preset fixtures | INDEX |
| `fixtures/README.md` | 705 | `f6bc4a001948ebf27d30e5d35d487137804d2ca4cb0eac05534ce3ea9533de54` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-A-flat/README.md` | 205 | `59175523b9dd675d0f4188a8bf561a86366b90b223822cccf0a53821a798af45` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-A-flat/config.json` | 85 | `3932523fc8ba5936eeb66b96266e2838169227ae2ca204a4151d54bfd7ba4090` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-A-flat/prices.csv` | 359 | `9277569efa3233f9decf9c440bda24e575e50ea6df2a865491f1a50aa333abf8` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-A-flat/targets.json` | 166 | `f9dab92cffc85057718ceda687f178b743a5af3fb023e9547ee1d66459cbb1dd` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-B-drift/README.md` | 186 | `e8e5236dc16713c9fecb1d56ebd030bb4d6a2a7c3492b7dc1fa68626d49cd536` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-B-drift/config.json` | 84 | `9cd99ced44ab574b73ae2dda220071242f656d04e2317143c5f97d9d1bc69685` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-B-drift/prices.csv` | 359 | `2786b6f5a23004f212834645851e7c003a5ceeccf15fcd62bcd1059066dfeabd` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-B-drift/targets.json` | 166 | `c0110e13823d2711ebd6a5c2bd873085b10682ebecf3c890b3457bd678da3fb5` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-C-rotation/README.md` | 182 | `c4f001f17130392ac07516ee48f9b7816f82faf2c99f6c13ced80abf108ee431` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-C-rotation/config.json` | 85 | `3932523fc8ba5936eeb66b96266e2838169227ae2ca204a4151d54bfd7ba4090` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-C-rotation/prices.csv` | 303 | `b092a50d61b967ae9780a520f82fdf68d6c2b3540e823288cce46ef79be7829e` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-C-rotation/targets.json` | 216 | `08bf96f3d83bae41bc961eb62293a1f47824394dd868c6e4c20244776566c958` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-D-cash-constraint/README.md` | 303 | `217133776bdf94442db61bc7c9ade93c9e72be9b5160e5b3936fc6f65ac6fc7f` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-D-cash-constraint/config.json` | 88 | `c8c0cbdecd19e07d6f14883a1b68af45a76f036cc557af040a5f35417a183346` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-D-cash-constraint/prices.csv` | 247 | `d1a841ea3f3bd0ddf7cb87e98a542b8ccbd858bfc6b4c68dd02725eac8fc041a` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-D-cash-constraint/targets.json` | 230 | `3d64422925d0731ccec8aac41299ed1e3711fb10caa898ac5272c4efc8933a00` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-E-drawdown/README.md` | 186 | `e2d06696682c741fa284a611ea71b34763f22dce8021d763f5964f68f6582751` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-E-drawdown/config.json` | 84 | `9cd99ced44ab574b73ae2dda220071242f656d04e2317143c5f97d9d1bc69685` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-E-drawdown/prices.csv` | 166 | `97622b683168e2165c23cfd566fb00092480dacf63ecba32bd9f83925198b362` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-E-drawdown/targets.json` | 152 | `c0e1c8b4eb55ca024f7c57b9f85f419d18274e8b09ac134ee07b13bcdeedf1e7` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-F-cash-only/README.md` | 203 | `c1f2785c9e234e6f060ebd9a21572ab0e1a5d04977370c762e39af0ee7ebcd02` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-F-cash-only/config.json` | 85 | `3932523fc8ba5936eeb66b96266e2838169227ae2ca204a4151d54bfd7ba4090` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-F-cash-only/prices.csv` | 197 | `f613342a19c0e0721682662eabea2b825591b91648ab9696e0db8efd0631bf2c` | Synthetic preset fixtures | INDEX |
| `fixtures/WR-F-cash-only/targets.json` | 204 | `bbf4e6afd33d14cad04d3e244d2a61ee48972825ba925187e7e30121debbbce8` | Synthetic preset fixtures | INDEX |
| `pyproject.toml` | 759 | `b63afd36e7d5b02754812d3e0e621fd919575e90b97a222a8ef6a9d7053b35a9` | Packaging metadata | YES (pack) |
| `requirements.in` | 140 | `53235cfe7a43da334c455140ddbaca529c93379b9ad484e4563dd9af4f5a3d6e` | Direct dependency pins | YES (pack) |
| `requirements.lock` | 822 | `4a104c1660e96aa854e73a4a7a5a06cc6d6526ebb9b62614fbe7c8e124fa0c01` | Pinned verified environment | INDEX |
| `scripts/.gitkeep` | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | Release, benchmark, and evidence tooling | INDEX |
| `scripts/benchmark_replay.py` | 3786 | `7839db5dffc723a517e234396199683801ff1eaa6a2978b76b3ad00e7928446c` | Release, benchmark, and evidence tooling | YES (pack) |
| `scripts/make_review_packs.py` | 8178 | `ec49584969e1e40e890ab8bd68c0cef9d103c072ddbe810f4683ccc432e14cfd` | Release, benchmark, and evidence tooling | YES (pack) |
| `scripts/render_ui_evidence.py` | 3361 | `108c982e53f9a4651f3e2bcd28ecf81787eb14ee237797a9a0c91ab03a0e9cc2` | Release, benchmark, and evidence tooling | YES (pack) |
| `scripts/verify_release.py` | 11590 | `6b298b554eaacf24e256d2f37dfa5ae17d84e2323c6326df9b0eee3dc81139d7` | Release, benchmark, and evidence tooling | YES (pack) |
| `src/weightreplay/__init__.py` | 129 | `2467851d24b38f659bc2693ffe26e232b5b49cd9e58bdfe8f592898afd3d8c6a` | Core contracts, validation, CLI | YES (pack) |
| `src/weightreplay/__main__.py` | 60 | `d3a83c7b07a1d86a1a8815659720b5ebbaff3364374f4f62578c6f8fb7bae790` | Core contracts, validation, CLI | YES (pack) |
| `src/weightreplay/cli.py` | 6629 | `009f8a3e801660f1a3e671cfdefe1addb91478e442ca06d193fed188a390d2f3` | Core contracts, validation, CLI | YES (pack) |
| `src/weightreplay/contracts.py` | 12200 | `c223a79e35d87cdb041d38fca886216615842764f0394a266d9ffd58e8d31d1b` | Core contracts, validation, CLI | YES (pack) |
| `src/weightreplay/engine/__init__.py` | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | Replay engine (execution, metrics, witness) | YES (pack) |
| `src/weightreplay/engine/execution.py` | 11376 | `860d1715659b666aa1372da670686b8406d1e494054bcc2c28fa94fa5c4a682b` | Replay engine (execution, metrics, witness) | YES (pack) |
| `src/weightreplay/engine/metrics.py` | 3863 | `2546a5a47a4274654b52d8393371377834936595acfd2f46aa7bc5464836043d` | Replay engine (execution, metrics, witness) | YES (pack) |
| `src/weightreplay/engine/replay.py` | 10985 | `7a181c16639d5183d60df4ea036ede66f1f638bdf7c66ea0b57e9a4208f5da19` | Replay engine (execution, metrics, witness) | YES (pack) |
| `src/weightreplay/engine/state.py` | 868 | `f13810d4af37f505a7c023aaca70ba37f85018ad85443258b090582becaaf261` | Replay engine (execution, metrics, witness) | YES (pack) |
| `src/weightreplay/engine/witness.py` | 1469 | `12aefa33016d057decef00b5916749b5f10f41375267608947be99c0fb221cdf` | Replay engine (execution, metrics, witness) | YES (pack) |
| `src/weightreplay/io/__init__.py` | 165 | `f323f3b5bafe39936a11bd89ca857f9f04a38472b89e30c34a5588c650903418` | Input parsing and deterministic exports | YES (pack) |
| `src/weightreplay/io/_input.py` | 918 | `ac2a3a8a121ac626711987436131a7f98ca8fe89debb2eba4dbe685e8224367d` | Input parsing and deterministic exports | YES (pack) |
| `src/weightreplay/io/exports.py` | 10876 | `a8d828aea988262ba79f06c21a6f0702410cdf3ef1dc21630a8019ccd8259443` | Input parsing and deterministic exports | YES (pack) |
| `src/weightreplay/io/hashing.py` | 141 | `dad5c72503b9f580991e36da112515a097435589f7aebd6bbbe62f05def24522` | Input parsing and deterministic exports | YES (pack) |
| `src/weightreplay/io/loading.py` | 2877 | `94d1276645e7d4a1b2eb0e86b8407988adc252273ea75d71e79239bf005642a4` | Input parsing and deterministic exports | YES (pack) |
| `src/weightreplay/io/prices_csv.py` | 4833 | `2ba2a9a1f8cc1cd627fc9d2a3a961838a6a6622577321c4f10e28897fb6c9709` | Input parsing and deterministic exports | YES (pack) |
| `src/weightreplay/io/targets_json.py` | 9331 | `b24dcbceaab3610d1bfc623168e7deb8aea9cf317aff5def0a5562873c6aeb58` | Input parsing and deterministic exports | YES (pack) |
| `src/weightreplay/ui/__init__.py` | 346 | `f2291e433afead99c5defd100df20a7d25e3a79e8b9b0c74a2a3e396be57dae7` | Streamlit UI views and charts | YES (pack) |
| `src/weightreplay/ui/charts.py` | 6521 | `6bf2c8438d6bff9f288ffcdb30326a2b363c3905d974f7ec29da8482dbfca645` | Streamlit UI views and charts | YES (pack) |
| `src/weightreplay/ui/views.py` | 6686 | `fffdae5bba609de2e26b16fcb1e0a77646e46221490b789f254781206e73994a` | Streamlit UI views and charts | YES (pack) |
| `src/weightreplay/validation.py` | 7826 | `730c30a45c2d51d2025cd4be254fddb3c31493e93bd64f02d6e134ec6d3657d8` | Core contracts, validation, CLI | YES (pack) |
| `tests/oracle_reference.py` | 11620 | `1a6ce7341d54bc6326a0f223ca11e8dabf45254344dac4edd90f76e52fcfe704` | Independent oracle reference implementation | YES (pack) |
| `tests/test_accounting.py` | 10959 | `9a89cb8b4023b3c0617c47ef2887638db1cd1e821ca378d6cbce51bde9d7e235` | Test suite | YES (pack) |
| `tests/test_cli.py` | 8781 | `7ead00ee28ae25c9e32f732e3342fe9bc54799abd6be986a3c582af0dfc5ae57` | Test suite | YES (pack) |
| `tests/test_contracts.py` | 14125 | `0ca86a90b7932f24d35645db9d722add992ec9f99abf430dc154c899c7767685` | Test suite | YES (pack) |
| `tests/test_exports.py` | 11654 | `f2f2e4c3e9ef91e177e3fb4828e88042397ba0c11b87bad405c6e384d32dc3e7` | Test suite | YES (pack) |
| `tests/test_fixtures_load.py` | 3447 | `fd8611c363ce28e0ff24fcd91dca73fd3367b02930b8f48af003069b6b5e92e3` | Test suite | YES (pack) |
| `tests/test_import.py` | 10365 | `35bbbd517cad191545509cd920ee31125ec84efbf230ed052bc1e6c6ea2e1ea9` | Test suite | YES (pack) |
| `tests/test_import_lines.py` | 6263 | `5ce245c64569a78db285907dacd4e8f0296c326c6f51bbd46fa4923d2afd4fa9` | Test suite | YES (pack) |
| `tests/test_integration.py` | 16233 | `dc38ede87a9120d83eda4d708eeb63ee04330aba24e9b241094666cbaf565fe4` | Test suite | YES (pack) |
| `tests/test_limits.py` | 7722 | `649833439faa0f6f020c5de1facd9ea2f40d0275cb75f0bebc97c3955c3dd2ac` | Test suite | YES (pack) |
| `tests/test_metrics.py` | 4963 | `2924ccc4a02ae9117a9911793523c16d0f7d791fa699c7dec031b71b09983e06` | Test suite | YES (pack) |
| `tests/test_oracle.py` | 28160 | `02a7322e2ea4d457ef8bda33b5fd9ae33803005ad35aced47030cda2673bbba8` | Test suite | YES (pack) |
| `tests/test_replay.py` | 8083 | `20d467772383f057aca4ffe9e6eaab5c787c93b9dfd3f230474bf0622aeb2e7f` | Test suite | YES (pack) |
| `tests/test_review_regressions.py` | 15517 | `de35f8743034d7e2ff85d1b8bf5686abe262833c2b679c7588853e0dcfb0aa23` | Test suite | YES (pack) |
| `tests/test_smoke.py` | 235 | `2bfd47cb04e2c46156a360469fa1e4697bd5818da2b9d8743764750ce427022e` | Test suite | YES (pack) |
| `tests/test_ui_smoke.py` | 9304 | `f90560b0d94e8b6d57a08322ffa8d823b305ab1e8e4928f46bc0baabd8adbd5a` | Test suite | YES (pack) |
| `tests/test_witness.py` | 5650 | `b376b4a96cf9050e5fb307763bb0738e3b9f3ab9731fcf0a9f3f0b3c804d7add` | Test suite | YES (pack) |
