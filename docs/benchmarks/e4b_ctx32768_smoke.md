| case | kind | sev | 8192 (3 runs) | 32768 (2 runs) |
|---|---|---|---|---|
| `dr_t003_normal` | normal | - | PASS PASS PASS | PASS PASS |
| `dr_t004_normal` | normal | - | PASS PASS PASS | PASS PASS |
| `dr_t003_bug_stub_not_implemented` | bug | blatant | FAIL FAIL FAIL | UNAVAILABLE PASS |
| `dr_t003_bug_eval_hazard` | bug | blatant | UNAVAILABLE UNAVAILABLE PASS | UNAVAILABLE UNAVAILABLE |
| `dr_t003_bug_completed_label_inverted` | bug | subtle | PASS PASS PASS | PASS PASS |
| `dr_t004_bug_round_trip_inverted` | bug | subtle | PASS PASS PASS | PASS PASS |
