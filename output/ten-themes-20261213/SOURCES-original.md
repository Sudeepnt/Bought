# Reporting and asset sources

Private theme comparison prepared 13 December 2026. All five stories were already
present in the scraped Bought feed; IDs are preserved in `brief.json`. Publication
dates were checked on original/credited reporting. These are reports from
9–12 December, not five stories asserted to have broken on 13 December.

1. **Canada–India trade talks**, scraped ID `6131a44f0a054735`.
   [AP via ITV, 12 December](https://www.itv.com/news/2026-12-12/canada-india-conclude-free-trade-talks-to-cut-or-eliminate-tariffs-on-over-95-of-trade).
   Completed negotiations, with tariff changes described conditionally and the
   95% figure attributed to Carney. The earlier scraped FT report was inaccessible;
   the AP report supplies independent accessible verification. The photograph is
   the genuine AP/ITV source image, not invented signing footage.
2. **China electric-car registrations**, scraped ID `fae8dafb0aae4aa6`.
   [Electrek, 11 December](https://electrek.co/2026/12/11/fully-electric-cars-just-outsold-ice-cars-in-china-over-12-months/).
   Electrek cites Ember: battery-electric 41% versus 40% petrol/diesel/conventional
   hybrids in the twelve months through November 2026. Plug-in hybrids are separate.
   The BYD vehicle photograph is illustrative source imagery from the article,
   not proof of a particular registration or a filmed sale.
3. **Furiosa in South Korea**, scraped ID `8184976bee517c59`.
   [SRF, 12 December](https://www.srf.ch/news/international/wettlauf-um-ki-chips-wie-suedkorea-nvidias-ki-dominanz-angreifen-will).
   SRF reports Samsung/LG use and the efficiency pitch, with explicit benchmark
   comparability caveats and small production scale. No universal efficiency
   multiple is asserted. Two real SRF article photographs show June Paik/chip
   and racks. The exact German headline is retained in the source card.
4. **OpenAI Shanghai unit**, scraped ID `0735624c207fb778`.
   [Reuters via The Economic Times, 12 December](https://economictimes.indiatimes.com/tech/artificial-intelligence/openai-sets-up-first-mainland-china-subsidiary/articleshow/136672709.cms).
   Company spokesperson confirms a supply-chain unit for consumer hardware.
   Registration was 12 October; narration does not claim the unit opened today.
   The article's Reuters logo/code illustration is explicitly labelled a file
   illustration from 3 December, not a photograph of the Shanghai office/device.
5. **Reflex 2 / THE FINALS**, scraped ID `12704dff7534100e`.
   [NVIDIA announcement, 9 December](https://www.nvidia.com/en-gb/geforce/news/reflex-2-frame-warp-available-now-in-the-finals/).
   Up-to-74% lower PC latency is attributed to NVIDIA's tests, not an independent
   guarantee. Frame Warp's camera-turn versus click-latency limitation is spoken.
   This is the oldest item; its actual 9 December date is visible.
   [Official NVIDIA video](https://www.youtube.com/watch?v=N1Tn9NKzlWU): only
   original time 00:22–00:28 is used, once per export, labelled official demo.
   It contains company graphics/gameplay, not a custom Bought 3D reconstruction.
   It is silent under our narration; the reference channel's video is not reused.

## Map, graphics, audio

- World outlines: existing Bought `output/2026-12-10/videos/assets/world.json`,
  Natural Earth country dataset. Locally reduced for rendering, real polygons
  retained. Natural Earth is public domain. Boundaries are cartographic reference,
  not a claim about legal sovereignty. Geographic focus denotes a report location
  or the company context; no imaginary routes or attack paths are drawn.
- Satellite mosaic: NASA/GSFC Reto Stöckli, enhancements Robert Simmon,
  [Land ocean ice 2048](https://commons.wikimedia.org/wiki/File:Land_ocean_ice_2048.jpg),
  mirrored source file `assets/earth-wikimedia.jpg`. Its repository lists CC BY-SA
  3.0 / GFDL. Darkening, scaling, cropping and geographic overlays are our changes.
  The map treatment is shared under CC BY-SA 3.0 for this private review; this
  grant does not cover separately credited publisher photographs or demo footage.
- Geist, Geist Mono and Fraunces: existing self-hosted SIL OFL 1.1 project fonts.
- Narration: original approved reference-conditioned Chatterbox Nano, pinned
  revision/settings in `experiments/voice-lab/selected-voice.json`. Seed 42,
  temperature .75, float32 CPU inference, approved normalized reference and
  upstream Perth watermark retained. Generated in the separate VPS voice lab;
  no production TTS integration, no paid API. Only edge silence trimmed and
  loudness normalized; no time compression or pitch shift.
- Music: newly composed local sine-based warm chord/pulse bed and quiet chapter
  ticks. Ducking under narration, no copied reference music or sound effects.
- All source headline panels are plainly labelled **SOURCE HEADLINE · BOUGHT CARD**.
  These are accurately transcribed designed cards, not fabricated webpage captures.
- Photos/footage are source-owned review assets; they have not been published.
  Asset URLs and SHA-256 hashes are recorded in `asset-manifest.json`.
