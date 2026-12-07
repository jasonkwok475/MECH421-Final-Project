# Phase 2 - critique of the main analyst's claims

Context: the analyst was told "around 10 cm" beforehand. Every choice that lands near 10-11 cm therefore needs independent justification. Numbers come from my runs (see phase1_blind.md; claim checks are in runs `run_02cx...` and `run_7n14...`).

| # | Claim | Verdict |
|---|---|---|
| 1 | Data above about 2.2 GHz is invalid; cut at 2.2 GHz | **Partly supported** |
| 2 | At 1.5 GHz every ice session shows one merged echo near 0.99 m | **Partly supported** |
| 3 | Two echoes at 0.5-2.2 GHz; gaps 0.196 / 0.191 / 0.188 m | **Reproduced; the robustness claim is not supported** |
| 4 | Session halves agree within about 1 cm | **Supported** (IWS1, IWS2 first half) |
| 5 | Picking bias ≤ about 1 cm | **Partly supported** |
| 6 | Top echo matches water and metal at 20 cm | **Partly supported** |
| 7 | Bottom/top +6.1 dB vs about 7 dB Fresnel | **Partly supported** (number reproduced, uncertainty ignored) |
| 8 | Meltwater under the block | **Not supported as a conclusion** |
| 9 | Exclusions | **Supported** (reasons are sound; inclusion would not help the 10 cm claim) |
| 10 | Roof background fine | **Supported, but beside the point** |
| 11 | 10-11 cm ± about 1 cm | **Not supported**: the uncertainty is about 3x too small, and the detection itself is not validated |

## Claim by claim

**1. Band cutoff.**
- What I reproduce: the mean |S11| over 2.2-2.7 GHz is +2.8 dB.
- That average is dominated by 2.39-2.7 GHz (+9.9 dB, peak +13.4 dB). Over 2.2-2.39 GHz the mean is -10.5 dB (max -4.5 dB), which is physically fine.
- The first point with |S11| > 1 in any sweep is 2.392 GHz; the mean exceeds 1 from 2.414 GHz. There is also a non-physical single point at 1.82 GHz, which the analyst did not mention.
- Single-sweep noise:

  | Band (GHz) | Noise (dB) |
  |---|---|
  | 0.5-1.5 | -43.5 |
  | 1.5-2.2 | -27.2 |
  | 2.2-2.39 | -23.8 |
  | 2.39-2.7 | -7.7 |

  There is no step at 2.2 GHz. The step is at about 2.39 GHz, with a gradual rise from about 1.45 GHz.
- So 2.2 GHz is not justified by the stated criterion. The criterion gives about 2.35-2.39 GHz; a noise criterion gives about 1.45 GHz.
- This matters because the answer drifts with the cutoff. Using the analyst's own rule:

  | Session | Thickness from f2 = 1.8 to 2.35 GHz |
  |---|---|
  | IceWaterSky1 | 12.2 → 10.0 cm |
  | IceWaterSky2 | 12.7 → 9.9 cm |

- 2.2 GHz is not the cutoff that gives exactly 10 cm, so I see no evidence that it was picked to hit the prior. But it was not independently derived either. The band choice alone moves the result by ±1.3 cm.

**2. One merged echo at 1.5 GHz.**
- Supported in part: no session resolves two echoes at 0.5-1.5 GHz. In simulation, 0.10-0.20 m separations cannot be resolved there.
- "Near 0.99 m" is too tidy:
  - IceWaterSky1/IceWater1.5/IceSky1: 0.98-0.99 m
  - Ice1.5GSky_114719 (ice on concrete, same "20 cm" note): 1.07-1.08 m
  - IceWaterRoof3 vs Roof3b (both "30 cm"): 1.13 vs 1.00 m
- Placement repeatability is about ±7 cm.

**3 and 4. The two echoes.**
- I reproduce the analyst's picks to ±3 mm (0.846/1.043, 0.880/1.072, 0.869/1.055 m), and the halves are stable.
- Across f1 0.5-0.75 GHz, f2 1.9-2.35 GHz and Hann/Kaiser/Blackman windows, the separation ranges from 0.16 to 0.26 m (5-95 %), and the pair is not resolved in 15-47 % of combinations. IceSky1 shows only one peak in the window for f2 < 2.1 GHz.
- **Key bias test.** The analyst's own rule ("two strongest peaks in 0.75-1.2 m", Hann, 0.5-2.2 GHz) applied to background-only data (Sky first half minus second half) returns peaks at 0.832 and 1.014 m, which converts to **10.3 cm**. Sky first-5 minus last-5 gives 0.833 and 1.036 m, or **11.4 cm**.
- Those control amplitudes are 5-10x smaller than the ice echoes (0.0036 vs 0.0175 at the top position). So the targets are not pure artifacts. But the system's own residual structure sits at the same two ranges, which means the rule plus window would produce a "10-11 cm" answer even from drift.
- The 0.75-1.2 m window by itself is not the problem (my 0.7-1.25 m search gives the same picks). The problem is that the window contains fixed-position system features.

**5. Picking bias.**
- My simulation (ideal reflectors, amplitude ratio 0.5, Hann, 0.5-2.2 GHz): true gap 0.16 m reads as 0.187 m (+2.7 cm air, about +1.5 cm ice); 0.18 reads as 0.192 m; 0.20 reads as 0.198 m.
- "≤ 1 cm" holds only if the true gap is 0.18 m or more. The bias depends on band: separation rises systematically with f1, by about +4 cm from f1 = 0.5 to 0.75 GHz.
- The simulation also assumes a non-dispersive antenna. There is no single-reflector reference above 1.5 GHz to check this.

**6. Top echo location.**
- My values: water 0.84-0.90 m, Day-1 metal 0.836-0.838 m (low band). The match is within the ±7 cm placement scatter.
- The match is consistent, but it is weak evidence: the background-only residual also peaks at 0.83 m, and the 11-minute Sky drift control leaves a 0.014 peak at about 0.8 m, comparable to the top echo.

**7. Amplitude ratio.**
- Reproduced: 0.0351/0.0175 = +6.0 dB for IceWaterSky1.
- Ignored by the analyst:
  - Residual control at the top position is 0.0036-0.0051, which is ±1.5-3 dB on the top amplitude.
  - Overlapping-peak interference near the resolution limit.
  - Near-field spreading difference between the top and bottom echoes.
  - Frequency-dependent antenna gain.
- "6.1 vs 7 dB" agreement is within an error bar of about ±3 dB, so it is not a meaningful test.

**8. Meltwater under the block.**
- The +3.7 dB measurement for IceSky1 is reproduced (0.0211/0.0138), but with ±2.5 dB uncertainty from the control residual alone.
- It lies between dry concrete (-5.6 dB) and a water film (+7 dB). Other explanations fit equally well:
  - wet or saturated concrete (eps 10-20 gives about 0 to +3.6 dB);
  - a puddle of meltwater around the block, in the beam footprint;
  - a drift-inflated or drift-deflated top echo;
  - antenna dispersion creating a late hump (no wide-band single-reflector reference exists to exclude this).
- The data are compatible with a wet interface, but they do not show meltwater specifically.

**9. Exclusions.**
- The reasons are sound:
  - Day2/Ice1.5GSky: median std 0.036 and a drifting session.
  - Top-level Ice1.5GSky pair: raw |S11| at 0.5 GHz is 0.46 vs 0.70-0.76 elsewhere, so the antenna environment differs.
  - Sky1.5: outlier sweeps 10-12.
- Including them does not rescue or change the 10 cm claim. They are all 0.5-1.5 GHz, which cannot resolve the gap. Day2/Ice1.5GSky alone shows two humps at 0.85/1.10 m (about 14 cm) and is noisy.
- Two exclusions the analyst missed:
  - IceWaterSky2 should be cut to its first about 30 sweeps, not just flagged. Later sweeps put the peak at 1.15 m.
  - Water1.5GSky has a 4x weaker echo and outlier sweeps.

**10. Roof background.**
- Roof minus Sky1.5b peaks at 0.004 (about -48 dB), so the claim is fine.
- The bigger issue is temporal drift of the background: Sky at 18:34 vs Sky1.5b at 18:45 gives 0.014 (-37 dB) at about 0.8 m. That is not tested by this claim.

**11. Final answer.**
- eps' 2.9-3.4 alone gives ±0.5 cm (0.196/1.70 = 11.5 cm to 0.196/1.84 = 10.6 cm). So the analyst's "±1 cm from eps' alone" is even generous for eps'.
- But they omitted:
  - band choice: ±1.3 cm
  - window and f1: separations of 0.16-0.26 m
  - picking bias: -0.5 to -1.5 cm
  - session spread
- Realistic total: **11 ± 3.5 cm (8-15 cm)**, and that is conditional on the two humps being ice top and bottom.
- Validating that interpretation needs:
  - a wide-band (to about 2.35 GHz) single-reflector reference (metal or water) to show that one echo gives one hump;
  - repeated backgrounds bracketing each target;
  - a measurement of a block of known thickness.

## Overall
- The analyst's picks are reproducible, and the 10-11 cm result is plausible. My blind estimate (11 cm, 8-15 cm) overlaps it.
- Signs of confirmation bias:
  - a cutoff (2.2 GHz) that is not the one their own criterion implies;
  - a fixed-window two-peak rule that also returns about 10-11 cm on background-only data;
  - error bars that cover only eps';
  - a physical inference (meltwater) drawn from a ±3 dB-uncertain amplitude ratio.
- Downgrade the conclusion to "a two-echo structure consistent with about 11 cm ice, not yet validated against system artifacts".
