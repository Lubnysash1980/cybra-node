# Portable Ledger + data-only Binary Mixer | Node V96 candidate

Local TEST and read-only verification of the **exact private V95 and V96 releases**, builds 4fd96fad9e0c5430 and 8500fcdba089ae28. No real funds, exchange API, wallet access, MAIN, PM2, server login, private source or records. Node 22+, tested on Node 24.24.0 Linux x64; no npm packages. Other builds are blocked until their exact capsule and launcher pins are independently reviewed.

## Private V95/V96 browser setup (existing controls)

1. Owner opens the existing private page /qa-browser-ledger, obtains the V95/V96 dual-token encrypted HTML launcher, and keeps both original random tokens separately. If using Node keygen first, open each generated local key file on your device and paste its token into its corresponding user-owned V95/V96 token field; never send those tokens through chat or cloud. The encrypted HTML is the only file selected for additional wrapping.
2. Disconnect network and sensors manually before opening the original encrypted HTML. Browser checks network state and blocks runtime networking; it cannot disable OS hardware. For actual cryptographic device use, open /qa-ledger-entry?local=1 after the owner installs the existing SIS and enrolls a platform passkey; WebAuthn PRF and local OS UV must actually work. Node does not emulate passkeys or claim biometric/physical identity.
3. Create folders for keys and ciphertext on different owner-controlled storage. Prefer Termux internal private storage for key files (POSIX access mode 0600). Filesystem access mode and separate directories are not a hardware/cold-storage proof.

## Node menu / commands

Run from the extracted bundle root; output paths must be new and parent directories exist. Never store recovery key and ciphertext in the same directory. Three independent secret files (token A, token B, outer recovery key) stay under your control:

    node qa/portable-ledger-v96/portable.mjs
    node qa/portable-ledger-v96/portable.mjs --keygen path-a/token.a path-b/token.b
    node qa/portable-ledger-v96/portable.mjs --verify Ledger.html path-a/token.a path-b/token.b
    node qa/portable-ledger-v96/portable.mjs --seal Ledger.html path-a/token.a path-b/token.b vault/Ledger.cybra recovery/outer.key
    node qa/portable-ledger-v96/portable.mjs --restore vault/Ledger.cybra recovery/outer.key path-a/token.a path-b/token.b restored.html

If already holding original two V95/V96 tokens, there is no need to generate replacements. Save each existing token as a separate local 64-character lowercase hexadecimal file (optional final newline), no other values, and chmod 600 on supported OS. Node rejects insecure POSIX key permissions and symlink inputs. The extra outer key is a device-generated random 32-byte secret, emitted to a new separate key file only; it never bypasses the inner original two-token encryption. No hidden recovery key, account recovery or server copy. Losing a required key makes that encrypted copy unrecoverable. Make owner-controlled protected backups of the key files separately from ciphertext. Node restores exact original encrypted HTML bytes, not the decrypted DB; it verifies pinned launcher, capsule, runtime, WASM, migrations, checkpoint and media hashes before writing. It never executes embedded HTML/Worker. Hash checking does not replace independent DB integrity, device or owner authentication.

The original browser SIS passkey file format .cybra-sis is a different device-bound wrapper: use the existing SIS with its passkey and original profile; this Node tool does not decrypt it. To recover the inner HTML via Node you need the original encrypted HTML (or this new outer portable envelope) plus owner-held keys. Node's additional wrapper is not an OS biometric authenticator.

## Mixer TEST

    node qa/portable-ledger-v96/mixer-runtime.mjs --self-test
    node --test qa/portable-ledger-v96/portable.test.mjs qa/portable-ledger-v96/mixer-runtime.test.mjs

The bundle contains four exact original PAPER source modules placed at qa/unified-paper/; they retain the original comments and verified SHA pins. The data-only mixer compares two synthetic ordered chains, rejects stale/future, malformed, duplicate or mismatching observations, and never authorizes actual transfers or trades. Tests also invoke the exact existing original unified PAPER gate, mismatch/expiry/noise HOLD, recovery and Safe Stop. No source changes to V95/V91.

Optional private V95 and V96 integration tests (requires the owner's authorized exact native source and compiled Worker; private source is not in this bundle):

    CYBRA_V95_PRIVATE_SOURCE=/path/to/exact/V95 node --test qa/portable-ledger-v96/private-v95-integration.test.mjs
    CYBRA_V96_PRIVATE_SOURCE=/path/to/exact/V96 node --test qa/portable-ledger-v96/private-v96-integration.test.mjs

Tests create only isolated synthetic QA checkpoints, not genuine owner records. Run result is in evidence.json. See mapping.json for TEST / read-only / restore / mixer / SIS boundaries. Do not run from a live trading process or merge/deploy before independent QA/OPS/Safety/IT evidence.
