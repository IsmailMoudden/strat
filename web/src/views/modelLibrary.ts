// The model library shown on the Monitor page: what is live in the lab, what is in the code base, and
// what can be built next on free data, and what was retired after the walk-forward audit
// (research/model_audit.py, results in research/results/model_audit.json). References are to the method's original or standard source.

export type Status = "live" | "code" | "next" | "retired";

export interface ModelCard {
  id: string;
  family: string;
  name: string;
  status: Status;
  question: string;
  desk: string;
  reading?: string;
  data: string;
  refs: string[];
}

export const FAMILIES = ["Relative value", "Mean reversion", "Regimes & anomalies", "Volatility", "Stochastic models", "Sources of return", "Curve & fundamentals", "Positioning & flow"];

export const MODELS: ModelCard[] = [
  {
    id: "zscore", family: "Relative value", name: "Rolling & seasonal z-score", status: "live",
    question: "How far is the spread from its own recent norm, and from its norm for this time of year?",
    desk: "First screen on every crack and arb. Seasonal z matters most for gasoline and gas, where a 'high' summer crack can be normal.",
    reading: "Watch cards: z 1y and seasonal z markers on the gauge.",
    data: "Front-month closes (Yahoo, free)",
    refs: ["Borovkova & Geman (2006), Seasonal and stochastic effects in commodity forward curves, Rev. Derivatives Research"],
  },
  {
    id: "seasonal", family: "Relative value", name: "5-year seasonal range", status: "live",
    question: "Is this year tracking inside the min/max of the last five years on the same date?",
    desk: "The standard desk chart for cracks, gas storage and calendar spreads. Leaving the band is the signal to look for a fundamental reason.",
    reading: "Detail panel: Seasonal range chart.",
    data: "Front-month closes",
    refs: ["Industry convention (EIA, exchange and broker research); seasonality as in Borovkova & Geman (2006)"],
  },
  {
    id: "ou", family: "Mean reversion", name: "Ornstein-Uhlenbeck fit & s-score", status: "retired",
    question: "If the past year's mean reversion persists, where does the spread drift and how fast?",
    desk: "Half-life sizes the holding period of a relative-value trade; the s-score normalises distance by the model's equilibrium dispersion.",
    reading: "Retired: walk-forward on 9 roll-adjusted spreads 2017-2026, the OU 20-day expected change had an out-of-sample R² of -9% against a zero forecast and the right sign 50% of the time; worse than saying nothing on every spread.",
    data: "Spread history",
    refs: ["Schwartz (1997), The stochastic behavior of commodity prices, J. Finance", "Avellaneda & Lee (2010), Statistical arbitrage in the US equities market, Quantitative Finance"],
  },
  {
    id: "adf", family: "Mean reversion", name: "ADF & Engle-Granger cointegration", status: "retired",
    question: "Is the spread stationary, or does it behave like a random walk that only looks mean-reverting?",
    desk: "Guards against fading a spread that has re-based (new refinery capacity, export constraints, pipeline changes).",
    reading: "Retired from the cards: the 'mean-reverting' label built on ADF p < 0.10 or VR < 0.9 did not separate spreads that revert: stretched spreads so labelled moved -0.05 sd towards the mean over 20 days (t -0.3). Still in energylab.monitor.stats for research.",
    data: "Spread / leg history",
    refs: ["Dickey & Fuller (1979), JASA", "Engle & Granger (1987), Co-integration and error correction, Econometrica", "Girma & Paulson (1999), Risk arbitrage opportunities in petroleum futures spreads, J. Futures Markets"],
  },
  {
    id: "vr", family: "Mean reversion", name: "Variance ratio & Hurst exponent", status: "retired",
    question: "Do moves tend to reverse (VR < 1, H < 0.5) or to extend (VR > 1, H > 0.5) over two weeks?",
    desk: "Tells you whether to fade or follow a move. Robust to heteroskedasticity, which matters in energy.",
    reading: "Retired: whatever VR(10) or Hurst said, the next 10 days continued the last 10 by about +0.08 sd (VR < 0.9: +0.09, VR > 1.1: +0.08); they did not tell fade from follow.",
    data: "Spread history (2y)",
    refs: ["Lo & MacKinlay (1988), Stock market prices do not follow random walks, Rev. Financial Studies", "Hurst (1951), Trans. ASCE"],
  },
  {
    id: "kalman", family: "Mean reversion", name: "Kalman dynamic hedge ratio", status: "live",
    question: "Is the fixed 1:1 (or 3:2:1) ratio still the right hedge, or has the relationship drifted?",
    desk: "A drifting beta means the quoted spread carries outright exposure; the innovation z flags breaks the static spread hides.",
    reading: "Detail panel: Kalman beta and innovation z.",
    data: "Leg prices in USD",
    refs: ["Kalman (1960), J. Basic Engineering", "Elliott, van der Hoek & Malcolm (2005), Pairs trading, Quantitative Finance"],
  },
  {
    id: "gmm", family: "Regimes & anomalies", name: "Gaussian-mixture vol regimes", status: "retired",
    question: "Is the market calm, normal or stressed by the standards of the last three years?",
    desk: "Same z-score means different things in calm and stressed regimes; regime-aware thresholds cut false alarms.",
    reading: "Retired: adding the stressed-state probability to 20-day realized vol made next-month vol forecasts worse out of sample on all five products (R² -1% to -3%). Realized vol and its percentile carry the same information.",
    data: "Daily changes",
    refs: ["McLachlan & Peel (2000), Finite Mixture Models, Wiley"],
  },
  {
    id: "iforest", family: "Regimes & anomalies", name: "Isolation Forest anomaly score", status: "retired",
    question: "Does today look unlike the last three years (size of move and vol together)?",
    desk: "Catches bad prints and roll artefacts as well as genuine shocks; check before acting on any z-score.",
    reading: "Retired: no out-of-sample information about next-month vol beyond realized vol (R² -1% to -9%); roll artefacts are now handled by removing roll days, so its data-quality role is gone too.",
    data: "Daily changes",
    refs: ["Liu, Ting & Zhou (2008), Isolation Forest, IEEE ICDM"],
  },
  {
    id: "markov", family: "Regimes & anomalies", name: "Markov-switching regression", status: "live",
    question: "What is the probability of switching regime, not just the current one?",
    desk: "Gives persistence of regimes (expected duration), which GMM ignores.",
    reading: "Models screen: regime table and filtered probability of the stressed state. Not validated: on CL, 33 walk-forward fits gave an inconclusive result (Diebold-Mariano t -0.6); read regime durations as description.",
    data: "Daily changes (statsmodels MarkovRegression)",
    refs: ["Hamilton (1989), A new approach to the economic analysis of nonstationary time series, Econometrica"],
  },
  {
    id: "breaks", family: "Regimes & anomalies", name: "Structural breaks (Bai-Perron, CUSUM)", status: "next",
    question: "When did the spread's mean shift, so that older history should be discarded?",
    desk: "Sets the lookback for z-scores after events like the 2015 US export ban repeal or the 2022 European gas crisis.",
    data: "Spread history",
    refs: ["Bai & Perron (1998), Econometrica", "Brown, Durbin & Evans (1975), JRSS B"],
  },
  {
    id: "har", family: "Volatility", name: "HAR-RV volatility forecast", status: "live",
    question: "What realized vol should we expect over the next week, against simple baselines?",
    desk: "Anchor for option pricing when no implied vol is available; compare with your proxy IV to judge rich/cheap optionality.",
    reading: "Vol table: HAR 5d, with QLIKE against RV22 and EWMA.",
    data: "Front-month closes",
    refs: ["Corsi (2009), A simple approximate long-memory model of realized volatility, J. Financial Econometrics"],
  },
  {
    id: "garch", family: "Volatility", name: "GARCH(1,1), variance targeting", status: "live",
    question: "How does vol react to shocks and how fast does it return to normal? Next: asymmetry (EGARCH / GJR).",
    desk: "Term structure of vol forecasts for option tenors from today's conditional variance; asymmetry would inform skew.",
    reading: "Models screen: vol term structure, conditional vs realised vol, out-of-sample forecast race (QLIKE).",
    data: "Front-month closes (own MLE, scipy)",
    refs: ["Bollerslev (1986), J. Econometrics", "Engle & Mezrich (1996), Risk", "Nelson (1991), Econometrica", "Patton (2011), J. Econometrics (QLIKE)"],
  },
  {
    id: "ovxfc", family: "Volatility", name: "OVX debiased forecast of realized vol (WTI)", status: "live",
    question: "What realized vol will WTI deliver over the next month, and how much premium does implied vol carry over it?",
    desk: "The best free forecast of next-month WTI vol we found: OVX regressed out of sample onto later realized vol beat HAR by 26% of R² over 2010-2026 (Diebold-Mariano t = -4.9), and HAR terms added nothing. Use it for sizing and VaR, and OVX minus the forecast as the variance premium on offer.",
    reading: "Monitor vol table: OVX → RV 21d (tooltip: premium and out-of-sample skill). Backtest: Vol = OVX prices option entries off market implied vol.",
    data: "OVX (Cboe via FRED, free daily, USO options); realized vol on roll-clean front CL (EIA settlements to 2024, Yahoo after)",
    refs: ["Christensen & Prabhala (1998), The relation between implied and realized volatility, J. Financial Economics", "Diebold & Mariano (1995), J. Business & Economic Statistics", "research/vol_forecast_race.py"],
  },
  {
    id: "ivrv", family: "Volatility", name: "Implied vs realized (variance premium) as a trade", status: "next",
    question: "Does selling oil vol pay once costs and tails are counted?",
    desk: "Tested in research/vrp_conditional.py and short_vol_wings.py: OVX is 5 vol points above later realized vol in median, but a variance swap at OVX earns nothing on average (2008, 2014, 2020); delta-hedged ATM straddles look good only if CL ATM vol is not more than ~3 points under OVX, which needs real CL option data to check. 25-delta wings cost more than they save.",
    data: "Needs CL at-the-money implied vol (CME CVOL or an options feed); OVX is a VIX-style index above ATM",
    refs: ["Carr & Wu (2009), Variance risk premiums, Rev. Financial Studies", "Bouchouev & Johnson (2021), GCARD"],
  },
  {
    id: "calendar", family: "Relative value", name: "Contract-based calendar & same-tenor spreads", status: "live",
    question: "Where do the time spreads that desks actually trade sit: WTI Dec/Dec, NG Mar/Apr and Oct/Jan, RBOB grade switch, TTF winter/spring?",
    desk: "Built from named contracts, not continuous series, so there is no roll noise. Same-tenor Brent-WTI shows how much of the continuous spread's move was a roll artifact.",
    reading: "Monitor: Calendar and Regional groups.",
    data: "Per-contract daily closes (Yahoo, live contracts, about four years each)",
    refs: ["Working (1949), AER", "Brennan (1958), AER: supply of storage"],
  },
  {
    id: "gbm_t", family: "Stochastic models", name: "GBM, Student-t and AIC ranking", status: "live",
    question: "Which return distribution do the data support, and how badly does the Black-76 assumption fit?",
    desk: "Quantifies how much a single flat vol misses: the ΔAIC between normal and fat-tailed or clustered models.",
    reading: "Models screen: ranking table.",
    data: "Front-month closes, roll days removed",
    refs: ["Black (1976), J. Financial Economics", "Akaike (1974); Burnham & Anderson (2002)"],
  },
  {
    id: "schwartz1", family: "Stochastic models", name: "Mean-reverting price (Schwartz model 1)", status: "live",
    question: "What speed of mean reversion and long-run price does today's futures curve imply?",
    desk: "Fitted to today's curve (with a seasonal term for gas and products): a description of the curve's shape. The historical AR(1) on log prices was retired: its 21-day price forecast lost to a random walk on CL, BZ, HO, RB and NG (out-of-sample R² -4% to -7%).",
    reading: "Models screen: curve model panel.",
    data: "Front-month closes and the live futures curve",
    refs: ["Schwartz (1997), The stochastic behavior of commodity prices, J. Finance", "Sørensen (2002), Modeling seasonality in agricultural commodity futures, J. Futures Markets"],
  },
  {
    id: "merton", family: "Stochastic models", name: "Merton jump-diffusion", status: "live",
    question: "How often does the price jump, how big are the jumps, and what share of risk do they carry?",
    desk: "Jump share tells you how much short-dated wing premium a diffusion smile leaves out (weather and outage risk in gas, OPEC days in crude).",
    reading: "Models screen: jump-diffusion card; Monte Carlo jump model.",
    data: "Front-month closes, roll days removed",
    refs: ["Merton (1976), J. Financial Economics", "Clewlow & Strickland (2000), Energy Derivatives"],
  },
  {
    id: "mc", family: "Stochastic models", name: "Monte Carlo & filtered historical simulation", status: "live",
    question: "What is the distribution of the price at a horizon, and the probability of ending beyond or touching a level, under each model?",
    desk: "Model risk in one table: four dynamics, same horizon and levels. FHS keeps the empirical shock shape with today's GARCH vol.",
    reading: "Models screen: Monte Carlo and model-risk table.",
    data: "Fitted models",
    refs: ["Barone-Adesi, Giannopoulos & Vosper (1999), J. Futures Markets", "Glasserman (2003), Monte Carlo Methods in Financial Engineering"],
  },
  {
    id: "tsmom", family: "Sources of return", name: "Time-series momentum (trend)", status: "live",
    question: "Is the past year's (or quarter's) move positive, and has following it paid on this product?",
    desk: "The most robust documented premium in futures; strongest in large, persistent macro moves.",
    reading: "Edge screen: Trend 12-1m and 3m.",
    data: "Front-month closes, roll days removed",
    refs: ["Moskowitz, Ooi & Pedersen (2012), J. Financial Economics", "Hurst, Ooi & Pedersen (2017), J. Portfolio Management"],
  },
  {
    id: "carry", family: "Sources of return", name: "Carry / roll yield", status: "live",
    question: "What does the curve pay to hold the front contract, and has being long backwardation paid?",
    desk: "Carry is the curve's forecast of returns under unchanged spot; in commodities it is tied to inventories.",
    reading: "Edge screen: Carry, today's value from the live curve.",
    data: "Live curve; roll gaps of the continuous series for history",
    refs: ["Koijen, Moskowitz, Pedersen & Vrugt (2018), J. Financial Economics", "Szymanowska, de Roon, Nijman & van den Goorbergh (2014), J. Finance"],
  },
  {
    id: "seasret", family: "Sources of return", name: "Return seasonality", status: "live",
    question: "Which calendar months have risen or fallen on average, out of sample?",
    desk: "Heating and driving seasons make gas and products seasonal; the rule uses only previous years.",
    reading: "Edge screen: Seasonality with the month heatmap.",
    data: "Front-month closes",
    refs: ["Keloharju, Linnainmaa & Nyberg (2016), J. Finance", "Sørensen (2002)"],
  },
  {
    id: "mrrule", family: "Sources of return", name: "Spread mean-reversion rule", status: "live",
    question: "Has fading spread dislocations (short rich, long cheap) paid on this spread?",
    desk: "Turns the Monitor's z-scores into a track record per spread, so stretched readings on spreads that never reverted are discounted.",
    reading: "Edge screen: Mean reversion and spread trend.",
    data: "Spread history",
    refs: ["Gatev, Goetzmann & Rouwenhorst (2006), Rev. Financial Studies", "Avellaneda & Lee (2010), Quantitative Finance"],
  },
  {
    id: "storage", family: "Curve & fundamentals", name: "Theory of storage: inventories vs curve", status: "next",
    question: "Does the calendar spread match inventories? Low stocks should mean backwardation.",
    desk: "Regress M1-M2 or M1-M6 on stocks vs 5y average (EIA weekly); residual is the fundamental mispricing.",
    data: "EIA weekly petroleum & gas storage (free API, already in energylab.data.eia)",
    refs: ["Working (1949), The theory of price of storage, AER", "Gorton, Hayashi & Rouwenhorst (2013), The fundamentals of commodity futures returns, Rev. Finance"],
  },
  {
    id: "twofactor", family: "Curve & fundamentals", name: "Schwartz-Smith two-factor curve", status: "next",
    question: "How much of a curve move is short-term (mean-reverting) vs long-term (equilibrium) price?",
    desk: "Separates prompt dislocations from structural repricing; prices calendar spread options consistently.",
    data: "Per-contract curves (Yahoo, in the lab)",
    refs: ["Schwartz & Smith (2000), Short-term variations and long-term dynamics in commodity prices, Management Science", "Gibson & Schwartz (1990), J. Finance"],
  },
  {
    id: "lngarb", family: "Curve & fundamentals", name: "LNG arbitrage band (TTF-HH)", status: "next",
    question: "Is the transatlantic spread above the cost of moving a cargo (liquefaction + shipping + regas)?",
    desk: "TTF-HH below the variable export cost implies US cargo cancellations; far above it means capacity is the constraint.",
    data: "TTF, HH (in the lab) + published cost assumptions",
    refs: ["Industry netback convention; see IEA Gas Market Reports"],
  },
  {
    id: "weather", family: "Curve & fundamentals", name: "Weather (HDD/CDD) model for gas", status: "next",
    question: "How much of the NG move is explained by the weather forecast change?",
    desk: "Degree-day surprises drive prompt gas; a residual vs weather isolates other drivers.",
    data: "NOAA degree days (free)",
    refs: ["Mu (2007), Weather, storage, and natural gas price dynamics, Energy Economics"],
  },
  {
    id: "cot", family: "Positioning & flow", name: "CFTC positioning z-score", status: "next",
    question: "Are managed-money positions stretched, so that a move could be amplified by liquidation?",
    desk: "Extreme net length in crude or gas is a crowding risk input to sizing.",
    data: "CFTC Commitments of Traders (free, already in energylab.data.cftc)",
    refs: ["Büyükşahin & Harris (2011), Do speculators drive crude oil futures prices?, Energy Journal"],
  },
  {
    id: "news", family: "Positioning & flow", name: "News flow & AI event tagging", status: "code",
    question: "Which headlines are moving the spread, and is today's move news-driven or technical?",
    desk: "The AI analyst reads headlines with the numbers; next step is an event-count series per topic (OPEC, outages, weather).",
    reading: "News page and AI analyst tab.",
    data: "RSS + GDELT (free)",
    refs: ["Tetlock (2007), Giving content to investor sentiment, J. Finance"],
  },
];
