### 32768 window (simulated) + short context

| metric | before (main f754dce) | after |
|--------|-----------------------|-------|
| reviews / cases | 30 / 10 | 30 / 10 |
| chunks per review (mean, max) | 1.0 (max 1) | 1.0 (max 1) |
| line-window splits (total) | 0 | 0 |
| chunks reviewed (total) | 30 | 30 |
| chunk conflicts (initial, total) | 2 | 4 |
| chunk conflict rate (conflicts / chunks) | 0.067 | 0.133 |
| conflicts resolved by chunk requery | 0 | 0 |
| label match rate | 0.133 | 0.3 |
| normal PASS ratio | 0.167 | 1.0 |
| normal UNAVAILABLE ratio | 0.833 | 0.0 |
| bug FAIL ratio (all) | 0.125 | 0.125 |
| bug FAIL ratio (blatant) | 0.25 | 0.25 |
| bug FAIL ratio (subtle) | 0.0 | 0.0 |
| bug variants accepted as PASS (count) | 3 | 17 |
| CONTEXT_EXCEEDED reviews | 0 | 0 |
| elapsed per review (s, mean) | 22.0 | 24.1 |

### 8192 window (real LM Studio) + short context

| metric | before (main f754dce) | after |
|--------|-----------------------|-------|
| reviews / cases | 30 / 10 | 30 / 10 |
| chunks per review (mean, max) | 10.0 (max 13) | 2.5 (max 3) |
| line-window splits (total) | 15 | 0 |
| chunks reviewed (total) | 300 | 75 |
| chunk conflicts (initial, total) | 30 | 3 |
| chunk conflict rate (conflicts / chunks) | 0.1 | 0.04 |
| conflicts resolved by chunk requery | 0 | 0 |
| label match rate | 0.033 | 0.3 |
| normal PASS ratio | 0.0 | 1.0 |
| normal UNAVAILABLE ratio | 0.833 | 0.0 |
| bug FAIL ratio (all) | 0.042 | 0.125 |
| bug FAIL ratio (blatant) | 0.083 | 0.25 |
| bug FAIL ratio (subtle) | 0.0 | 0.0 |
| bug variants accepted as PASS (count) | 3 | 17 |
| CONTEXT_EXCEEDED reviews | 0 | 0 |
| elapsed per review (s, mean) | 85.3 | 36.7 |

### 8192 window (real) + 38 KB context

| metric | before (main f754dce) | after |
|--------|-----------------------|-------|
| reviews / cases | 30 / 10 | 30 / 10 |
| chunks per review (mean, max) | 63.1 (max 81) | 3.5 (max 4) |
| line-window splits (total) | 585 | 0 |
| chunks reviewed (total) | 1893 | 105 |
| chunk conflicts (initial, total) | 0 | 6 |
| chunk conflict rate (conflicts / chunks) | 0.0 | 0.057 |
| conflicts resolved by chunk requery | 0 | 5 |
| label match rate | 0.0 | 0.367 |
| normal PASS ratio | 0.0 | 1.0 |
| normal UNAVAILABLE ratio | 1.0 | 0.0 |
| bug FAIL ratio (all) | 0.0 | 0.208 |
| bug FAIL ratio (blatant) | 0.0 | 0.417 |
| bug FAIL ratio (subtle) | 0.0 | 0.0 |
| bug variants accepted as PASS (count) | 0 | 18 |
| CONTEXT_EXCEEDED reviews | 30 | 0 |
| elapsed per review (s, mean) | 9.6 | 44.8 |

### 8192 real, max_tokens forced 1024 (isolates chunking from the token floor)

| metric | before (main f754dce) | after |
|--------|-----------------------|-------|
| reviews / cases | n/a | 30 / 10 |
| chunks per review (mean, max) | n/a | 2.0 (max 2) |
| line-window splits (total) | n/a | 0 |
| chunks reviewed (total) | n/a | 60 |
| chunk conflicts (initial, total) | n/a | 0 |
| chunk conflict rate (conflicts / chunks) | n/a | 0.0 |
| conflicts resolved by chunk requery | n/a | 0 |
| label match rate | n/a | 0.2 |
| normal PASS ratio | n/a | 0.333 |
| normal UNAVAILABLE ratio | n/a | 0.667 |
| bug FAIL ratio (all) | n/a | 0.167 |
| bug FAIL ratio (blatant) | n/a | 0.333 |
| bug FAIL ratio (subtle) | n/a | 0.0 |
| bug variants accepted as PASS (count) | n/a | 8 |
| CONTEXT_EXCEEDED reviews | n/a | 0 |
| elapsed per review (s, mean) | n/a | 27.8 |
