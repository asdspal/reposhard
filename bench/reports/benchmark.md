# Benchmark report (R-018, every number MEASURED)

tasks: 10  successes A: 0  B: 2

| task | base commit | id8 | index setup s | A invocations | A outcome | B invocations | B outcome |
|---|---|---|---|---|---|---|---|
| astropy__astropy-12907 | d16bfe05a744 | e77814bd | 188.592 | 7 | budget_exhausted | 2 | success |
| astropy__astropy-13033 | 298ccb478e6b | 267e0402 | 180.848 | 1 | budget_exhausted | 1 | missing_target |
| astropy__astropy-13236 | 6ed769d58d89 | 9935edd7 | 188.812 | 1 | budget_exhausted | 1 | missing_target |
| astropy__astropy-13398 | 6500928dc0e5 | 3d36c5e6 | 207.862 | 1 | budget_exhausted | 3 | budget_exhausted |
| astropy__astropy-13453 | 19cc80471739 | 125cea51 | 242.602 | 1 | budget_exhausted | 1 | missing_target |
| astropy__astropy-13579 | 0df94ff70979 | d2910750 | 185.101 | 1 | budget_exhausted | 4 | missing_target |
| astropy__astropy-13977 | 5250b2442501 | 0bd73118 | 212.821 | 1 | budget_exhausted | 1 | missing_target |
| astropy__astropy-14096 | 1a4462d72eb0 | 81a22f3b | 179.853 | 1 | budget_exhausted | 1 | missing_target |
| astropy__astropy-14182 | a5917978be39 | fba5e008 | 197.592 | 1 | budget_exhausted | 2 | missing_target |
| astropy__astropy-14309 | cdb66059a2fe | 142eeb03 | 191.549 | 1 | budget_exhausted | 1 | success |

failure reasons: {"budget_exhausted": 11, "missing_target": 7}
total bytes: 21109  total tokens: 6449  wall seconds: 2045.079
non-code targets (reported, never decide success): 0
budgets per arm: 42 invocations, 65536 bytes, 8192 tokens, 60 seconds
