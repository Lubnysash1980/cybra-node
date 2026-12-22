# CYBRA Ledger — підготовка реальних рейлів, холодного зберігання та Pool

Стан: кандидат для незалежного рев'ю, не реліз і не дозвіл на фінансові операції.

## Вихідні ревізії та маршрути
- PR85 (UAH hold/void/refund fixtures + PR80 owner switch): 5c0691f3c531bc5be5a0f623dfc48d4381c84d14.
- PR81 (distinct 50 bindings; escrow/journal/HUB integrity): 03a444bcee3f107bf1988695715bcb706b9a92d9.
- PR82 (incoming hold fixture): be9b9bafa2a3de6cc2fa2b6a50489a48be579625.
- PR83 (read-only FX quote fixture): 651d5dba30cd2a3b7d565ddc8763bea1417b4118.
- PR84 (security mapping only): debaf0de47bcd8085d08206640ea33e9de1572f6.
- Board test/real token display and local EVM evidence candidate: cybra-ads 7d0ba34be16c42664874747a430c8efb73df5750.
- Canonical 50 Ledger scenarios are unchanged. PR81..83 source changes are combined in this candidate on top of PR85; PR84 requirements transferred as a separate proposed mapping section. No merge in main or approval of the earlier PRs.
- Registry: cyber-parliament-gpt d75824d9270e682b9f6a5e761b70df07ac8a48c2; Parliament mapping a41e8ae1de4cfaccf62776e59fffe50c5e78a021. Current runtime_dispatch=false. P09/P01 scope; P02 IT; P10 financial/legal review; P04/P07 security/hash; P11 independent QA; P03 OPS; P05 NEURO/P06 fix/P08 Builder only isolated candidates.

## Separate rails — not interchangeable
| Rail | Present code | Required real evidence |
|---|---|---|
| UAH card hold | Finance Runtime OFF/MOCK/LIVE config (existing), guarded invoice/hold assembly, mock hold/cancel/refund | Official test credential at owner terminal; signed provider webhook plus independent status, full sandbox cycle, institution/merchant authorization, explicit per-operation approval, settlement reconciliation. Bank hold is not cold custody. |
| Incoming bank transfers | Incoming fixture accepts and assigns synthetic references; held remains held | Authorized banking/PSP contract explicitly allowing receipt, safeguarding and disbursement. Segregated client balances, unique external statement references, no payment request from mere assignment. |
| BSC tokens | Board testnet/local EVM, unsigned transfer preview, read-only finalized balance | Exact supported chain and token contract; verify public receiving address on hardware screen, not token-contract address; vetted hardware signer and clear-signing UX; independent finality and ledger reconciliation. User confirms exact amount, fee, destination and network physically. No seed, PIN, private key, raw signed transaction to AI/Hub. |
| Pool | FX quote comparison fixture and test inventory | Licensed custody/payment partner or legally permitted model; provider-specific contract for each geography and function. Separate own commission tokens/revenue from client assets; no automatic FX/trading, no commingling or using held assets to fund fees. |
| Hardware Ledger | Existing cold snapshot is encrypted data backup, not hardware wallet custody | Device model, firmware, genuine-check via official app, wallet app compatibility with OS/device; use supported Ledger Device Management Kit / Ethereum signer (on-device address verification and clear signing). No blind signing and no programmatic seed import/export. USB/BLE permission explicitly granted and revocable. Separate reception address and decision to sign. |
| AI safety | Synthetic matching advisory in ops/ledger-release-review/review.py; 12 real gates stay UNVERIFIED | AI reviews sanitized discrepancies, risks, missing evidence via CYBRA Parliament + IT; cannot grant approvals, sign, change receiver, override deterministic rules, extract keys, execute recovery or submit transactions. |

References (official):
- https://api.monobank.ua/docs/acquiring.html
- https://monobank.ua/api-docs/acquiring/metody/oplata-v-zastosunku/post--api--merchant--invoice--cancel
- https://developers.ledger.com/docs/device-interaction/dmk-kmp/how_to/eth_signer
- https://eur-lex.europa.eu/eli/reg/2023/1114/oj/eng (where applicable, arts. 70/75).
Legal scope requires qualified jurisdiction-specific review; no claim a wallet, pooled account, foreign company or token commission eliminates legal/regulatory duties.

## Safe handoff
The new advisory module takes strictly synthetic TEST references, exact commit, independent fixture source IDs and integer base units. It distinguishes a bank hold from segregated PSP custody, validates testnet chain 97, detects changed reference/amount/recipient/rail, and treats uncertain, reversed and pending statuses as reconciliation-required. Any matching fixture stays FIXTURE_MATCH_ONLY. Digest is a correlation handle, not authentication; no signed provider proof. It never returns operational authorization. Do not connect it to live dispatch. No PIIs, account balances, keys, production references, executable commands or signed transaction bytes may be pasted into the private ChatGPT plugin. The existing plugin Ledger workflow can review the sanitized advisory result interactively; no automatic invocation or separate AI service added by this branch.

## HUB, Fix and Recovery
Use a pristine exact checkout on owner's trusted hardware, a new private evidence directory, no production credentials/configuration, and existing HUB once profile. The QA list now includes UAH finance tests, Pool quote fixture and the synthetic review test; original 50 distinct mappings unchanged. Existing supervisor calls independent inventory, Ledger QA, mapped platform integration and verify_autofix.py. Binary Fix and Smart Dump verify isolated fixture copies only; never overwrite live journal, restore lost reservation markers or replay an uncertain transfer. Reconcile with provider before reopening any real case. No continuous process is started and no Actions are requested by this plan.

Physical tests still required: device authenticity, display address match, clear signing testnet, rejection/disconnection, transport permission revocation, independent provider sandbox lifecycle, authorized bank/PSP reconciliation, actual authorized backup/restore review (not production Golden during this check). Required independent IT/Safety/QA/OPS/financial approval and exact release evidence. All live flags remain false.
