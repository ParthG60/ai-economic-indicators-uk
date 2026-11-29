# AI Economic Indicators — UK

## Goal
Replicate the Stanford Digital Economy Lab's **AI Economic Indicators (AIEI)** for the
**UK economy**. Stanford's project: https://digitaleconomy.stanford.edu/project/indicators/

The AIEI is a high-frequency measurement dashboard tracking AI's economic footprint along
three tracks. This project builds a UK analogue using UK data sources.

## The Stanford framework (what we're replicating)
Three components, from Research Note #1 (June 2026):

1. **Canaries Dashboard — labour market.** Monthly employment trends sliced by worker age
   × occupational AI exposure. Core finding: early-career workers (22–25) in AI-exposed
   occupations show ~16% relative employment declines post-ChatGPT; older workers stable.
   Automation-type usage correlates with declines; augmentation does not. Built on ADP
   payroll microdata + Eloundou et al. (2024) exposure scores + Anthropic Economic Index
   automation/augmentation ratios.

2. **Transformation Tracker — macro.** 11 aggregate indicators of "AI takeoff" (explosive
   capital-driven growth): output/TFP/labour-productivity growth, capital share, ICT-equipment
   investment, IPP/Info&Comms investment shares, real rates, energy & electricity generation.
   Flows shown as YoY growth, shares logit-transformed; each scored by how far
   today's value sits above its 1997–2019 trend (residual SDs → neutral/mild/strong/contra).
   Rationale traces to Nordhaus (2021) "Are We Approaching an Economic Singularity?".

   **UK-tuned indicator set (ours, 11 live).** The US and UK sit on opposite sides of the AI supply
   chain (US = producer, UK = adopter), so we diverge from a blind 12-clone:
   - DROP the NESO datacentre-demand projection (a forecast, not observed) → ADD electricity
     **generation** growth (DESNZ ET 5.1), the observed analogue. UK generation is flat/falling,
     a noisier AI proxy than in the US.
   - ADD **ICT-services imports** growth (ONS BoP `FJDL`): the UK's AI capital deepening arrives
     as imported cloud/compute, not domestic capital stock. (Computer-services imports doubled
     2019→2024, £5.3bn→£11.2bn — our clearest UK takeoff signal.)
   - The hardware/capital-composition panel uses **ICT-equipment investment as a share of business
     investment** (ONS *Business investment by asset*, live quarterly, `EDOP`/`NPEL`) and **primary
     energy consumption** growth (DESNZ ET 1.2). We retired the two annual ONS *capital-stock*
     ratios (IP-equipment share, software share of software+R&D) — both frozen at 2024 on the Blue
     Book cycle ("Next release: to be announced"), low-signal, and each already covered by a live
     quarterly flow twin in the set.
   - OMIT Network-Adjusted Private Capital Share (Stanford #6/#7): needs IO tables + a domestic
     electronics supply chain the UK lacks — structurally weak signal.
   - FLAG the capital share as noisier than the US (North Sea oil, finance, housing) and the
     domestic-capital shares as structurally muted (AI hardware imported).

3. **Adoption Monitor — surveys.** Six figures, each with a credible regular source:
   1. **Diffusion** — ONS BICS firm adoption (10+ employees, quarterly) + Ofcom adult use (annual).
   2. **Public opinion (2-panel)** — YouGov GB *optimistic-vs-pessimistic* tracker (pessimism 34% in
      2024 → 52% in Sep 2026; the sharpest GB signal) alongside ONS OPN *benefits-vs-risks* three-way
      (live, Table 8, the regular official series). Replaced the flat "AI will benefit me" tracker.
   3. **Firm expectations** — BoE Decision Maker Panel: expected 3-year AI effect on productivity
      vs headcount (~2.5k CFOs/CEOs, quarterly waves).
   4. **Usage intensity** — OpenAI Signals: UK domain topic composition, monthly (Jul 2024 onward).
   5. **Anthropic cross-check (country)** — Claude usage per adult by country (Anthropic Economic Index,
      May 2026 snapshot).
   6. **Anthropic cross-check (UK profile)** — UK work vs personal vs coursework, top request topics.
      Anthropic publishes only two monthly snapshots (Apr+May 2026), so this is a cross-section, not a
      time series; it complements, not replaces, the OpenAI monthly line.

   The sporadic, unweighted PR polls (BCC/Atos, Lloyds) and one-off DSIT polls stay excluded. YouGov
   is now used for the optimism/pessimism *direction* (it moves and is weighted), but it has no 2025
   point for that exact wording, so ONS OPN remains the regular official spine alongside it.

## UK replication strategy (draft — to refine)
| Stanford input | US source | UK analogue (candidate) |
|---|---|---|
| Payroll microdata | ADP | HMRC PAYE RTI (ONS earnings/employment), ASHE, LFS |
| Occupational AI exposure | Eloundou et al. SOC scores | ILO 2025 GenAI index + Anthropic AEI (mapped SOC2020 via ISCO-08) |
| Automation/augmentation | Anthropic Economic Index | AEI is occupation-level, reusable |
| Macro takeoff series | BEA/BLS/FRED | ONS national accounts, productivity, capital stock |
| Adoption surveys | Gallup/Pew/Bick et al. | ONS BICS, DSIT, BoE DMP, Lloyds, BCC |
| Enterprise spend/revenue | (n/a) | Stripe AI Index (UK cut); Ramp excluded (US-only) |

## Constraints / open questions
- RESOLVED (v2): the payroll microdata gap is closed with **HMRC PAYE RTI** — a monthly administrative
  census of ~30m employees by age and by industry, plus gross hires/separations, from Jul 2014. No UKDS
  download, no survey attrition. It does NOT cross age × industry (section-level only), so the
  age-×-occupation cut still relies on the LFS microdata (kept as an optional local-only deep-dive).
- Occupation crosswalk US SOC → UK SOC 2020 required for exposure scores. Done via ISCO-08.
- TFP: the annual ONS MFP release is frozen at 2024; replaced by a live quarterly implied Solow
  residual (calibrated vs the official annual series, corr ~0.81).

## Status
See STATUS.md. Reference papers in `reference/` (AIEI note + Canaries paper, with .txt extracts).
