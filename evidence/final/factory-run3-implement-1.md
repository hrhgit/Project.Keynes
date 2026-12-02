Extended the economy save self-test. The reader passed the new cases without a production fix. [Economy POD self-test](~/.keynes-factory/work/gdext/src/runtime_economy_pod_selftest.cpp:910)

- Every strict prefix, including the empty input, was refused without a crash and returned a non-empty error.
- A flipped body byte returned `economy_pod_ecp1_checksum`. With a recomputed checksum, the wrong marker and unsupported ABI each returned `economy_pod_ecp1_header_invalid`, and the wrong receipt count returned `economy_pod_ecp1_receipt_size_mismatch`.
- Every refusal preserved the previously loaded state’s `state_hash()`. The valid round trip and older ABI cases still passed.

All five headless callers passed on both macOS arm64 builds, Debug and Release, using Godot 4.6.3. The temporary test projects used the system certificate file after Godot’s certificate lookup failed in the sandbox. [Godot TLS settings](https://docs.godotengine.org/en/4.6/tutorials/networking/ssl_certificates.html)

The three Debug determinism runs matched, and the static checks passed. [Determinism results](/private/tmp/keynes-101.MF6OIq/golden-debug/summary.json)

GitHub was unreachable, so validation used the local `fork/master` revision. Hosted Qodo review remains pending the factory commit.

