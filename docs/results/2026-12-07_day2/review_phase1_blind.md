# Phase 1 - blind analysis (written before opening claims_to_check.md)

All numbers below come from cells run with the Claude Science compute tool (runs `run_ryxqq...`, `run_d8m1...`, `run_1mr4...`, `run_g7pt...`, `run_phvg...`, `run_qaq3...`, `run_vk6n...`, `run_az7g...`). Separation grid saved to `/root/claude-science-work/claude-042486f3/.cache/review_agent/rev_sep_grid.csv`.

## Choices fixed before looking at range profiles
- Averaging: complex mean of sweeps after dropping sweeps whose mean |deviation| from the complex median exceeds 3x the session median.
- Background: complex mean of the matching background of the same frequency grid (Sky 0.5-2.7 for IceWaterSky1/2, IceSky1; Sky1.5_20261207-114528 for 0.5-1.5 Sky sessions; Roof for Roof sessions). Controls: Sky first-half minus second-half; Sky first-5 minus last-5; Sky(2.7, 18:34) minus Sky1.5b (18:45) on 0.5-1.5 (an 11-minute drift control); Roof minus Sky1.5b; Sky1.5 minus Sky1.5b.
- Band chosen only from data quality: discard any frequency where |S11| > 1 in any sweep (impossible for a passive load), and note where sweep-to-sweep scatter rises.
- Transform: zero-padded complex band-pass IFFT, |envelope|, distance = c*t/2 (air-equivalent, from the VNA port). Windows: Hann, Kaiser(beta=6), Blackman. Peak picking: local maxima of the envelope in 0.7-1.25 m with the second peak at least 25 % of the first.
- Thickness: h = (d_bottom - d_top) / sqrt(eps'), eps' in [2.9, 3.4] (sqrt 1.70-1.84).

## 1. Data quality
- 0.5-1.5 GHz sessions: no |S11| > 1 anywhere. Clean (median per-point std 0.001-0.007): Sky1.5b, Roof, IceWater1.5GSky, Ice1.5GSky_114719, IceWaterRoof1/2/3/3b, top-level Ice1.5GSky and _114453.
- Noisy / non-stationary: Day2/Ice1.5GSky (median std 0.036; sweeps 14-17 deviate 0.10-0.15, the whole session is offset ~0.07 from its own late mean); Sky1.5 (sweeps 10-12 deviate 0.07-0.15); Water1.5GSky (sweeps 28-30 and 39 deviate, and its echo is ~4x weaker than the other water sessions - probably not over water or a different geometry); Water1.5g and Water1.5g_b ended with a serial error (ClearCommError) but the recorded sweeps look normal.
- Top-level Ice1.5GSky / _114453 (no notes): raw |S11| at 0.5 GHz is 0.46 versus 0.70-0.76 in every other session. That is a different antenna environment or calibration state. Their range profiles (peak 0.66 m, amplitude 0.11, ~3x anything else) are not comparable with the rest. I would exclude them, or at least not pool them.
- IceWaterSky2 is not stationary: sweeps 1-30 show peaks at 1.04 / 0.86 m, while sweeps 31-62 show 1.15-1.16 / 0.80-0.91 m at lower amplitude. The block moved during the session (it was floating). Averaging all 62 sweeps mixes two geometries, so I used the first 30.
- 0.5-2.7 GHz sessions (Sky, IceWaterSky1/2, IceSky1): |S11| > 1 at 1.82 GHz in some sweeps of every session, and at every point from 2.392 GHz up (the mean exceeds 1 from 2.414 GHz; up to 6.2 at 2.57 GHz). The data above about 2.39 GHz is invalid, and the 1.82 GHz point is suspect. The sweep-to-sweep std rises more than 3x above roughly 1.45-1.67 GHz (0.002 at 1 GHz, 0.01-0.04 at 1.6-1.9 GHz, more than 0.1 above 2.4 GHz).
- Band from quality alone: the trusted band is 0.5-1.45 GHz (noise flat). The usable band is 0.5-2.35 GHz (|S11| <= 1, apart from the single 1.82 GHz point), with about 3-10x more noise above 1.45 GHz. **No quality criterion singles out 2.2 GHz; any cutoff from about 1.9 to 2.35 GHz is equally defensible.**

## 2. Time domain (summary)
- 0.5-1.45 / 0.5-1.5 GHz, all windows: one dominant echo per session.
  - Ice-in-water, 20 cm: 0.98-0.99 m (IceWaterSky1/IceWater1.5 amplitude ~0.044).
  - Ice on concrete: 0.99 m in IceSky1, but 1.07-1.08 m in Ice1.5b (9 minutes later, same "20 cm" note).
  - Water only, 20 cm: 0.84-0.90 m.
  - Day1 metal plate, 20 cm, using the Day2 background: 0.84 m.
  - IceWaterRoof3 and Roof3b (both "30 cm", back to back): 1.13 m and 1.00 m. That 13 cm discrepancy between repeats indicates positioning repeatability of roughly ±7 cm in absolute range.
  - The water-only and metal echoes put a target surface at 20 cm at about 0.84-0.90 m apparent.
- Resolution: band-pass B = 1 GHz gives c/2B = 15 cm (air-equivalent), about 22 cm with Hann. B = 1.7-1.85 GHz gives about 8 cm (about 12-13 cm with Hann). In simulation with ideal reflectors of amplitude ratio 0.5, the 0.5-1.5 GHz band does not resolve separations of 0.10-0.20 m. With 0.5-2.2 GHz, separations of 0.16 m or more are resolved, but the picker biases near-limit separations upward (true 0.16 gives 0.183-0.187; 0.18 gives 0.19; 0.20 gives 0.198).

## 3. Two echoes? Thickness
- Only the wide-band sessions (IceWaterSky1, IceWaterSky2 first half, IceSky1) show two peaks, and only once f2 is at least about 1.9 GHz (IceSky1 needs at least about 2.1 GHz). At 0.5-1.45 GHz every session shows a single peak.
- Across f1 in {0.5, 0.6, 0.7, 0.75} GHz, f2 in {1.9 ... 2.35} GHz and 3 windows (72 combinations per session), the pair was resolved in 79 %, 53 % and 85 % of combinations respectively.
  - Top echo: 0.79-0.89 m. This agrees with a surface at 20 cm.
  - Bottom echo: 1.03-1.09 m.
  - Separation: median 0.216 m, 5-95 % range 0.161-0.260 m. With f1 = 0.5 GHz the medians are 0.205 / 0.188 / 0.190 m.
  - The separation grows systematically as f1 rises (narrower band). This is the expected picking bias near the resolution limit, so the f1 = 0.5 values are the least biased.
  - Separation is stable within sessions (IWS1 halves 0.193 / 0.200 m; IWS2 blocks 1-2 0.178 / 0.180 m).
- Thickness, if both echoes are the ice top and bottom: central Delta about 0.195-0.205 m / 1.77 gives **h ≈ 11 cm**. Propagating Delta 0.16-0.26 m (band, window and session spread, plus about -0.02 m of picking bias) with sqrt(eps') 1.70-1.84 gives **h ≈ 8-15 cm (11 ± 3.5 cm)**. That is about 30 %, not a few percent. Absolute ranges carry a further ±7 cm placement uncertainty, which cancels in the difference only within a session.
- Not resolvable: anything from the 0.5-1.5 GHz sessions (IceWater1.5, Ice1.5*, Roof sessions). A template-deconvolution fit with the water-only or metal echoes as the pulse template was tried on 0.5-1.45 GHz and gave separations of 0.03-0.56 m depending on the template, with 20-60 % residual. That method is inconclusive and I give it no weight.

## 4. Evidence against a clean two-echo reading
- The background-vs-background controls show structure at the same place:
  - Sky halves: peaks at 0.83-0.85 m and about 1.02 m whenever f2 is at least 1.9 GHz, amplitude 0.0036-0.0058 at f2 = 2.2-2.35 GHz.
  - The putative top echo is only 0.0115-0.0175 at the same band, so top-echo SNR against the control is just 2-5x.
  - The 11-minute drift control (Sky 18:34 minus Sky1.5b 18:45) leaves a 0.014 peak at about 0.8 m even in the clean 0.5-1.45 GHz band, the same size as the top echo.
  - The "top" peak lies where antenna/cable drift residuals appear.
- There is no single-reflector reference above 1.5 GHz (water and metal stop at 1.5 GHz). So I cannot rule out that the Vivaldi's own dispersion or ringing over 1.5-2.35 GHz, where its raw |S11| reaches 0.8-0.9 at 1.55-1.82 GHz, splits one echo into two humps. A two-hump spacing of about 0.2 m means a spectral ripple period of about 0.75 GHz, only about 2.5 cycles across the band, which antenna gain variation can mimic.
- IceSky1 (on concrete) shows the same two-peak pattern with the deeper peak stronger, although a dry ice/concrete interface should reflect less than air/ice. This needs wet concrete or meltwater, or else points to an artifact common to all three sessions.
- The added information comes from 1.45-2.35 GHz, where noise is 3-10x higher and one point (1.82 GHz) is non-physical.
- Absolute peak positions shift by about 9 cm between nominally identical setups.

**Blind bottom line:** a two-peak structure consistent with ice of about 11 cm (8-15 cm) appears only with f2 of about 1.9-2.35 GHz in the three wide-band sessions. It is stable within those sessions, but it is not independently validated. A top-echo-sized residual appears in the background-only controls, and there is no wide-band single-reflector reference. I rate it a plausible but unconfirmed detection. Nothing is resolvable at 0.5-1.5 GHz.
